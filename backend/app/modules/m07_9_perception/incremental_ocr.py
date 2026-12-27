"""Incremental screen OCR and camera-aware selective text recognition engine."""

from __future__ import annotations

import time

import numpy as np

from backend.app.modules.m07_9_perception.change_detection import (
    compute_region_hash,
    detect_changed_regions,
)
from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import FreshnessStatus, ObservationType
from backend.app.modules.m07_9_perception.frames import (
    assess_frame_quality,
    has_camera_text_signal,
    is_camera_source,
)
from backend.app.modules.m07_9_perception.ocr_providers import OCRProvider
from backend.app.modules.m07_9_perception.region_cache import SessionOCRCache
from backend.app.modules.m07_9_perception.schemas import (
    FreshObservation,
    OCRRegionResult,
    OCRRegionState,
    VisualFrame,
)


class IncrementalOCREngine:
    """Executes region-level incremental OCR for screens and text-gated OCR for cameras."""

    def __init__(
        self,
        provider: OCRProvider,
        cache: SessionOCRCache,
        config: PerceptionConfig,
    ) -> None:
        """
        Input:
            provider (OCRProvider):
                Configured real or explicit test OCR provider.
            cache (SessionOCRCache):
                Session-isolated temporal region cache.
            config (PerceptionConfig):
                Thresholds controlling diffing, refresh intervals, and camera gating.

        Processing:
            1. Store dependencies and initialize per-session previous-frame references.

        Output:
            None.

        Edge Cases Considered:
            - Keeps per-session frame state strictly isolated in memory.
        """
        self._provider = provider
        self._cache = cache
        self._config = config
        self._prev_frames: dict[str, tuple[str, int, np.ndarray]] = {}
        self._last_camera_detect: dict[str, float] = {}
        self.full_ocr_calls: int = 0
        self.region_ocr_calls: int = 0
        self.skipped_ocr_calls: int = 0

    def _to_region_states(
        self,
        meta: VisualFrame,
        frame: np.ndarray,
        results: list[OCRRegionResult],
        now_s: float,
    ) -> list[OCRRegionState]:
        """
        Input:
            meta (VisualFrame):
                Source and frame provenance descriptor.
            frame (np.ndarray):
                RGB frame pixels used to hash each recognized region.
            results (list[OCRRegionResult]):
                OCR outputs in original frame coordinates.
            now_s (float):
                Observation timestamp.

        Processing:
            1. Compute lighting-tolerant content hash for each bounding box.
            2. Wrap each entry in a provenance-bearing `OCRRegionState`.

        Output:
            list[OCRRegionState]:
                Cache-ready OCR region states.

        Edge Cases Considered:
            - Preserves `source_generation` so source switches cleanly invalidate entries.
        """
        states: list[OCRRegionState] = []
        for item in results:
            states.append(
                OCRRegionState(
                    region_id=item.region_id,
                    session_id=meta.session_id,
                    source_id=meta.source_id,
                    source_generation=meta.source_generation,
                    frame_id=meta.frame_id,
                    region_bbox=item.bbox,
                    region_hash=compute_region_hash(frame, item.bbox),
                    recognized_text=item.text,
                    language=item.language,
                    recognition_confidence=item.recognition_confidence,
                    detection_confidence=item.detection_confidence,
                    provider_name=self._provider.provider_name,
                    model_version=self._provider.model_version,
                    observed_at=meta.captured_at,
                    last_verified_at=now_s,
                    last_updated_at=now_s,
                    coordinate_system=meta.coordinate_system,
                    transformation_metadata=meta.transformation_metadata,
                )
            )
        return states

    async def process_frame(
        self,
        meta: VisualFrame,
        frame: np.ndarray,
        force_full_refresh: bool = False,
        text_required: bool = False,
    ) -> tuple[FreshObservation, list[OCRRegionState]]:
        """
        Input:
            meta (VisualFrame):
                Device-agnostic frame descriptor.
            frame (np.ndarray):
                Normalized RGB frame pixels.
            force_full_refresh (bool):
                When True, bypass incremental cache reuse and run full-frame OCR.
            text_required (bool):
                When True, forces detection on uncertain camera frames.

        Processing:
            1. Route camera sources through quality assessment and text-presence gate
               (skipping expensive recognition when no text signal exists).
            2. For screen sources, run lightweight `detect_changed_regions` against the
               session's previous frame (same source & generation).
            3. Reuse cached OCR on unchanged / cursor-only frames.
            4. Invalidate overlapping regions on partial edits and run OCR strictly on
               changed boxes.
            5. Run full-frame refresh on first frame, scroll, window switch, resolution
               change, or periodic drift interval.
            6. On provider error, return explicit `UNAVAILABLE` observation (no mock!).

        Output:
            tuple[FreshObservation, list[OCRRegionState]]:
                Freshness-tagged observation and reconstructed active OCR region list.

        Edge Cases Considered:
            - Cursor-only movement reuses cached text with zero OCR invocations.
            - Scrolling and source changes invalidate stale cached regions completely.
            - Blurry camera frames emit explicit limitation instead of guessing text.
            - Provider failures never fabricate text or silently substitute mocks.
        """
        now_s = time.time()
        sid = meta.session_id

        # ── Camera branch: never apply blind screen differencing to camera video ──
        if is_camera_source(meta.source_type):
            prev_entry = self._prev_frames.get(sid)
            prev_img = (
                prev_entry[2]
                if prev_entry and prev_entry[:2] == (meta.source_id, meta.source_generation)
                else None
            )
            quality = assess_frame_quality(frame, prev_img, self._config)
            self._prev_frames[sid] = (meta.source_id, meta.source_generation, frame)

            has_text, stroke_score = has_camera_text_signal(frame)
            last_det = self._last_camera_detect.get(sid, 0.0)
            periodic_due = (now_s - last_det) >= self._config.camera_periodic_detect_seconds

            limitations: list[str] = []
            if quality.is_blurry:
                limitations.append("Camera frame appears blurry; clearer view requested.")
            if not quality.is_stable:
                limitations.append("High camera motion detected during frame capture.")

            if not force_full_refresh and not has_text and not (text_required and periodic_due):
                self.skipped_ocr_calls += 1
                self._cache.hits += 1
                return (
                    FreshObservation(
                        session_id=sid,
                        source_id=meta.source_id,
                        source_generation=meta.source_generation,
                        frame_id=meta.frame_id,
                        sequence_number=meta.sequence_number,
                        observation_type=ObservationType.TEXT_PRESENCE,
                        captured_at=meta.captured_at,
                        provider_name="CameraTextPresenceGate",
                        provider_version="1.0",
                        observed_features={
                            "text_present_candidate": False,
                            "stroke_score": stroke_score,
                            "visible_text": [],
                            "ocr_mode": "SKIPPED_NO_TEXT_SIGNAL",
                        },
                        confidence=round(1.0 - stroke_score, 3),
                        freshness_status=FreshnessStatus.FRESH,
                        limitations=limitations
                        + ["Absence of edge signal does not prove zero text exists."],
                    ),
                    [],
                )

            self._last_camera_detect[sid] = now_s
            try:
                self.full_ocr_calls += 1
                raw_results = await self._provider.extract_text(frame, regions=None)
            except Exception as exc:
                return (
                    FreshObservation(
                        session_id=sid,
                        source_id=meta.source_id,
                        source_generation=meta.source_generation,
                        frame_id=meta.frame_id,
                        sequence_number=meta.sequence_number,
                        observation_type=ObservationType.OCR_TEXT,
                        captured_at=meta.captured_at,
                        provider_name=self._provider.provider_name,
                        provider_version=self._provider.model_version,
                        observed_features={"visible_text": [], "error": str(exc)},
                        confidence=0.0,
                        freshness_status=FreshnessStatus.UNAVAILABLE,
                        limitations=[f"OCR provider error: {exc}"],
                    ),
                    [],
                )

            states = self._to_region_states(meta, frame, raw_results, now_s)
            self._cache.replace_all(sid, meta.source_id, meta.source_generation, states, now_s)
            texts = [s.recognized_text for s in states]
            return (
                FreshObservation(
                    session_id=sid,
                    source_id=meta.source_id,
                    source_generation=meta.source_generation,
                    frame_id=meta.frame_id,
                    sequence_number=meta.sequence_number,
                    observation_type=ObservationType.OCR_TEXT,
                    captured_at=meta.captured_at,
                    provider_name=self._provider.provider_name,
                    provider_version=self._provider.model_version,
                    observed_features={
                        "text_present_candidate": bool(texts),
                        "stroke_score": stroke_score,
                        "visible_text": texts,
                        "ocr_mode": "CAMERA_SELECTIVE_OCR",
                    },
                    evidence_references=[f"frame:{meta.frame_id}"],
                    confidence=0.85 if texts else 0.3,
                    freshness_status=FreshnessStatus.FRESH,
                    limitations=limitations,
                ),
                states,
            )

        # ── Screen branch: diff-gated incremental region OCR ──
        prev_entry = self._prev_frames.get(sid)
        prev_img = (
            prev_entry[2]
            if prev_entry and prev_entry[:2] == (meta.source_id, meta.source_generation)
            else None
        )
        change = detect_changed_regions(prev_img, frame, self._config)
        self._prev_frames[sid] = (meta.source_id, meta.source_generation, frame)

        periodic_full = self._cache.needs_full_refresh(
            sid, meta.source_id, meta.source_generation, now_s
        )
        must_full = force_full_refresh or change.is_full_scene_change or periodic_full

        if not must_full and not change.has_meaningful_change:
            cached_regions = self._cache.get_valid_regions(
                sid, meta.source_id, meta.source_generation, now_s
            )
            self.skipped_ocr_calls += 1
            self._cache.hits += 1
            return (
                FreshObservation(
                    session_id=sid,
                    source_id=meta.source_id,
                    source_generation=meta.source_generation,
                    frame_id=meta.frame_id,
                    sequence_number=meta.sequence_number,
                    observation_type=ObservationType.OCR_TEXT,
                    captured_at=meta.captured_at,
                    provider_name="SessionOCRCache",
                    provider_version="1.0",
                    observed_features={
                        "visible_text": [r.recognized_text for r in cached_regions],
                        "ocr_mode": "CACHE_HIT_CURSOR"
                        if change.is_cursor_only
                        else "CACHE_HIT_UNCHANGED",
                        "change_latency_ms": change.latency_ms,
                    },
                    evidence_references=[f"frame:{meta.frame_id}", "cache:verified_unchanged"],
                    confidence=0.9 if cached_regions else 0.2,
                    freshness_status=FreshnessStatus.CACHED_VERIFIED,
                ),
                cached_regions,
            )

        self._cache.misses += 1
        try:
            if must_full:
                self.full_ocr_calls += 1
                self._cache.invalidate_all(sid, meta.source_id, meta.source_generation)
                raw_results = await self._provider.extract_text(frame, regions=None)
                states = self._to_region_states(meta, frame, raw_results, now_s)
                self._cache.replace_all(sid, meta.source_id, meta.source_generation, states, now_s)
                ocr_mode = (
                    "FULL_REFRESH_SCROLL" if change.is_scroll_detected else "FULL_REFRESH_SCENE"
                )
            else:
                self.region_ocr_calls += 1
                self._cache.invalidate_regions(sid, change.changed_regions)
                raw_results = await self._provider.extract_text(
                    frame, regions=change.changed_regions
                )
                updated_states = self._to_region_states(meta, frame, raw_results, now_s)
                self._cache.upsert_regions(
                    sid, meta.source_id, meta.source_generation, updated_states
                )
                states = self._cache.get_valid_regions(
                    sid, meta.source_id, meta.source_generation, now_s
                )
                ocr_mode = f"INCREMENTAL_REGIONS_{len(change.changed_regions)}"
        except Exception as exc:
            return (
                FreshObservation(
                    session_id=sid,
                    source_id=meta.source_id,
                    source_generation=meta.source_generation,
                    frame_id=meta.frame_id,
                    sequence_number=meta.sequence_number,
                    observation_type=ObservationType.OCR_TEXT,
                    captured_at=meta.captured_at,
                    provider_name=self._provider.provider_name,
                    provider_version=self._provider.model_version,
                    observed_features={"visible_text": [], "error": str(exc)},
                    confidence=0.0,
                    freshness_status=FreshnessStatus.UNAVAILABLE,
                    limitations=[f"OCR provider error: {exc}"],
                ),
                [],
            )

        texts = [s.recognized_text for s in states]
        return (
            FreshObservation(
                session_id=sid,
                source_id=meta.source_id,
                source_generation=meta.source_generation,
                frame_id=meta.frame_id,
                sequence_number=meta.sequence_number,
                observation_type=ObservationType.OCR_TEXT,
                captured_at=meta.captured_at,
                provider_name=self._provider.provider_name,
                provider_version=self._provider.model_version,
                observed_features={
                    "visible_text": texts,
                    "ocr_mode": ocr_mode,
                    "changed_area_ratio": change.changed_area_ratio,
                    "change_latency_ms": change.latency_ms,
                },
                evidence_references=[f"frame:{meta.frame_id}"],
                confidence=0.9 if texts else 0.3,
                freshness_status=FreshnessStatus.FRESH,
            ),
            states,
        )

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Session ID to release.

        Processing:
            1. Remove cached frames, camera timestamps, and OCR region entries.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke on unknown session identifiers.
        """
        self._prev_frames.pop(session_id, None)
        self._last_camera_detect.pop(session_id, None)
        self._cache.clear_session(session_id)
