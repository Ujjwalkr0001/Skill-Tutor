"""Top-level orchestration service for Module 7.9 adaptive multimodal perception."""

from __future__ import annotations

from typing import Any

import numpy as np

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import (
    FreshnessStatus,
    PerceptionCapability,
    SourceType,
)
from backend.app.modules.m07_9_perception.frames import (
    AdaptiveFrameSampler,
    decode_image_bytes,
    normalize_frame,
)
from backend.app.modules.m07_9_perception.incremental_ocr import IncrementalOCREngine
from backend.app.modules.m07_9_perception.ocr_providers import (
    OCRProvider,
    RapidOCRProvider,
)
from backend.app.modules.m07_9_perception.region_cache import SessionOCRCache
from backend.app.modules.m07_9_perception.routing import (
    PerceptionRouter,
    QuestionDependencyRouter,
)
from backend.app.modules.m07_9_perception.schemas import (
    AggregatedObservedState,
    FreshObservation,
    PerceptionPlan,
    QuestionRoutingDecision,
    VisualFrame,
)
from backend.app.modules.m07_9_perception.state import ObservedStateAggregator
from backend.app.modules.m07_9_perception.workers import AsyncPerceptionPipeline


class AdaptivePerceptionService:
    """Coordinates routing, incremental OCR, caching, async workers, and state freshness."""

    def __init__(
        self,
        config: PerceptionConfig | None = None,
        provider: OCRProvider | None = None,
    ) -> None:
        """
        Input:
            config (PerceptionConfig | None):
                Optional runtime config override.
            provider (OCRProvider | None):
                Optional explicit OCR provider (defaults to CPU-tuned `RapidOCRProvider`).

        Processing:
            1. Instantiate cache, incremental engine, routers, aggregator, and async worker.

        Output:
            None.

        Edge Cases Considered:
            - Never silently instantiates a mock provider; mocks must be passed explicitly.
        """
        self.config = config or PerceptionConfig()
        self.provider: OCRProvider = provider or RapidOCRProvider(self.config)
        self.cache = SessionOCRCache(self.config)
        self.sampler = AdaptiveFrameSampler(self.config)
        self.ocr_engine = IncrementalOCREngine(self.provider, self.cache, self.config)
        self.perception_router = PerceptionRouter(self.config)
        self.question_router = QuestionDependencyRouter()
        self.aggregator = ObservedStateAggregator(self.config)
        self.pipeline = AsyncPerceptionPipeline(self.ocr_engine, self.aggregator, self.config)

    async def process_image_bytes(
        self,
        meta: VisualFrame,
        image_bytes: bytes,
        learning_objective: str = "",
        force_full_refresh: bool = False,
        learner_question_urgent: bool = False,
    ) -> tuple[PerceptionPlan, FreshObservation, AggregatedObservedState]:
        """
        Input:
            meta (VisualFrame):
                Provenance metadata for the incoming frame.
            image_bytes (bytes):
                Raw encoded PNG/JPEG/WebP frame bytes.
            learning_objective (str):
                Current lesson objective or expected-state summary.
            force_full_refresh (bool):
                Bypass incremental cache when explicitly requested.
            learner_question_urgent (bool):
                Elevate scheduling priority for an active learner voice question.

        Processing:
            1. Decode and normalize image bytes off the caller's critical path.
            2. Build a deterministic `PerceptionPlan` before invoking any OCR.
            3. Run incremental OCR only when plan includes `TEXT_DETECTION` or
               `TEXT_RECOGNITION` (or when `force_full_refresh=True`).
            4. Merge resulting observation into `ObservedStateAggregator`.

        Output:
            tuple[PerceptionPlan, FreshObservation, AggregatedObservedState]:
                Execution plan, single-frame observation, and aggregated session state.

        Edge Cases Considered:
            - Invalid image bytes raise `ValueError`.
            - Non-text vocational camera objectives skip OCR completely.
        """
        raw = decode_image_bytes(image_bytes)
        norm, _sx, _sy = normalize_frame(raw, max_width=1280)
        return await self.process_rgb_frame(
            meta=meta.model_copy(update={"width": norm.shape[1], "height": norm.shape[0]}),
            frame=norm,
            learning_objective=learning_objective,
            force_full_refresh=force_full_refresh,
            learner_question_urgent=learner_question_urgent,
        )

    async def process_rgb_frame(
        self,
        meta: VisualFrame,
        frame: np.ndarray,
        learning_objective: str = "",
        force_full_refresh: bool = False,
        learner_question_urgent: bool = False,
    ) -> tuple[PerceptionPlan, FreshObservation, AggregatedObservedState]:
        """
        Input:
            meta (VisualFrame):
                Provenance metadata for the frame.
            frame (np.ndarray):
                Normalized RGB image array.
            learning_objective (str):
                Current lesson objective cue.
            force_full_refresh (bool):
                When True, force full-frame OCR refresh.
            learner_question_urgent (bool):
                True when triggered by an urgent learner voice question.

        Processing:
            1. Build deterministic `PerceptionPlan`.
            2. Execute incremental/camera-gated OCR only if text capabilities are requested.
            3. Merge result into freshness-aware aggregator.

        Output:
            tuple[PerceptionPlan, FreshObservation, AggregatedObservedState]:
                Execution plan, frame observation, and merged session state.

        Edge Cases Considered:
            - Rejects out-of-order observations automatically via `aggregator`.
        """
        plan = self.perception_router.build_plan(
            session_id=meta.session_id,
            frame_id=meta.frame_id,
            source_type=meta.source_type,
            learning_objective=learning_objective,
            has_meaningful_change=True,
            learner_question_urgent=learner_question_urgent,
        )
        text_required = (
            PerceptionCapability.TEXT_RECOGNITION in plan.required_capabilities
            or PerceptionCapability.TEXT_DETECTION in plan.required_capabilities
        )
        obs, regions = await self.ocr_engine.process_frame(
            meta=meta,
            frame=frame,
            force_full_refresh=force_full_refresh,
            text_required=text_required,
        )
        agg, _accepted = self.aggregator.apply_observation(obs, regions=regions)
        return plan, obs, agg

    def route_voice_question(
        self,
        session_id: str,
        question_text: str,
    ) -> QuestionRoutingDecision:
        """
        Input:
            session_id (str):
                Active learner session identifier.
            question_text (str):
                Recognized learner spoken question.

        Processing:
            1. Look up current aggregated state freshness for OCR text.
            2. Classify question dependency so unrelated questions never block on OCR.

        Output:
            QuestionRoutingDecision:
                Decision indicating immediate response vs fresh-evidence fetch.

        Edge Cases Considered:
            - Returns `CONTEXT_INDEPENDENT` immediately when question is conceptual.
        """
        state = self.aggregator.get_state(session_id)
        if state is None:
            return self.question_router.classify(
                question_text,
                cached_freshness=FreshnessStatus.UNAVAILABLE,
                has_visible_evidence=False,
            )
        ocr_freshness = state.feature_freshness.get("OCR_TEXT", FreshnessStatus.UNAVAILABLE)
        return self.question_router.classify(
            question_text,
            cached_freshness=ocr_freshness,
            has_visible_evidence=bool(state.visible_text),
        )

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Terminated learner session identifier.

        Processing:
            1. Purge session frame references, OCR cache entries, and aggregated state.

        Output:
            None.

        Edge Cases Considered:
            - Prevents cross-session leakage of private learner screen/camera data.
        """
        self.ocr_engine.clear_session(session_id)
        self.aggregator.clear_session(session_id)

    async def health(self) -> dict[str, Any]:
        """
        Input:
            None.

        Processing:
            1. Gather provider readiness, cache stats, OCR invocation counters, and worker stats.

        Output:
            dict[str, Any]:
                Comprehensive telemetry snapshot for diagnostics and benchmarking.

        Edge Cases Considered:
            - Never exposes private recognized screen text inside telemetry payloads.
        """
        return {
            "provider": await self.provider.health_check(),
            "cache": self.cache.stats(),
            "ocr_invocations": {
                "full_ocr_calls": self.ocr_engine.full_ocr_calls,
                "region_ocr_calls": self.ocr_engine.region_ocr_calls,
                "skipped_ocr_calls": self.ocr_engine.skipped_ocr_calls,
            },
            "worker": self.pipeline.telemetry(),
            "supported_sources": [s.value for s in SourceType],
        }
