"""Pluggable OCR provider protocol, RapidOCR CPU implementation, and explicit mock provider."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any, Protocol

import numpy as np

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.schemas import BoundingBox, OCRRegionResult


class OCRProvider(Protocol):
    """Unified asynchronous OCR provider interface separating detection and recognition."""

    provider_name: str
    model_version: str

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Load underlying model weights once and optionally warm up inference sessions.

        Output:
            None.

        Edge Cases Considered:
            - Idempotent when invoked more than once.
        """
        ...

    async def detect_text_regions(self, frame: np.ndarray) -> list[BoundingBox]:
        """
        Input:
            frame (np.ndarray):
                RGB image array to inspect for text bounding boxes.

        Processing:
            1. Run lightweight text detection without character recognition.

        Output:
            list[BoundingBox]:
                Detected text bounding boxes in `frame` coordinates.

        Edge Cases Considered:
            - Returns empty list when no text is detected.
        """
        ...

    async def recognize_text_regions(
        self,
        frame: np.ndarray,
        regions: list[BoundingBox],
    ) -> list[OCRRegionResult]:
        """
        Input:
            frame (np.ndarray):
                Source RGB frame.
            regions (list[BoundingBox]):
                Target bounding boxes to recognize.

        Processing:
            1. Crop each requested region and run recognition.
            2. Map results back to original frame coordinates.

        Output:
            list[OCRRegionResult]:
                Recognized text entries aligned to input regions.

        Edge Cases Considered:
            - Skips degenerate zero-area regions cleanly.
        """
        ...

    async def extract_text(
        self,
        frame: np.ndarray,
        regions: list[BoundingBox] | None = None,
    ) -> list[OCRRegionResult]:
        """
        Input:
            frame (np.ndarray):
                Source RGB image.
            regions (list[BoundingBox] | None):
                Optional restricted regions; runs full-frame detection when None.

        Processing:
            1. Extract text from either the supplied regions or the entire frame.

        Output:
            list[OCRRegionResult]:
                Structured OCR results in original frame coordinates.

        Edge Cases Considered:
            - Never silently substitutes mock text when real inference fails.
        """
        ...

    async def health_check(self) -> dict[str, Any]:
        """
        Input:
            None.

        Processing:
            1. Report provider initialization and readiness status.

        Output:
            dict[str, Any]:
                Structured readiness report.

        Edge Cases Considered:
            - Safely reports `initialized=False` before startup completes.
        """
        ...

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Release cached inference sessions and worker resources.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke repeatedly.
        """
        ...


class RapidOCRProvider:
    """CPU-friendly ONNX RapidOCR provider with session reuse and explicit warm-up."""

    provider_name = "RapidOCR (ONNX CPU)"
    model_version = "rapidocr-onnxruntime"

    def __init__(self, config: PerceptionConfig) -> None:
        """
        Input:
            config (PerceptionConfig):
                Runtime settings including `det_limit_side_len` and `use_angle_cls`.

        Processing:
            1. Store configuration and prepare thread-safe lock for inference reuse.

        Output:
            None.

        Edge Cases Considered:
            - Defers heavy ONNX model loading until `initialize()` or first inference.
        """
        self._config = config
        self._engine: Any | None = None
        self._lock = threading.Lock()
        self.initialized: bool = False
        self.init_latency_ms: float = 0.0

    def _ensure_engine(self) -> Any:
        """
        Input:
            None.

        Processing:
            1. Instantiate `RapidOCR` once under `_lock` with CPU-tuned side length.

        Output:
            Any:
                Initialized `RapidOCR` engine instance.

        Edge Cases Considered:
            - Thread-safe double-checked initialization prevents duplicate model loads.
        """
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    t0 = time.perf_counter()
                    from rapidocr_onnxruntime import RapidOCR

                    self._engine = RapidOCR(
                        det_limit_side_len=self._config.det_limit_side_len,
                        det_limit_type="max",
                        use_cls=self._config.use_angle_cls,
                        intra_op_num_threads=self._config.intra_op_num_threads,
                        inter_op_num_threads=1,
                    )
                    self.init_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                    self.initialized = True
        return self._engine

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Load ONNX weights on a worker thread and run one tiny warm-up pass.

        Output:
            None.

        Edge Cases Considered:
            - Executes off the FastAPI asyncio event loop so startup stays non-blocking.
        """

        def _warmup() -> None:
            """
            Input:
                None.

            Processing:
                1. Load engine and execute a single blank warm-up call.

            Output:
                None.

            Edge Cases Considered:
                - Absorbs first-call ONNX graph compilation latency during startup.
            """
            eng = self._ensure_engine()
            dummy = np.full((64, 160, 3), 255, dtype=np.uint8)
            with self._lock:
                eng(dummy, use_det=False, use_cls=False, use_rec=True)

        await asyncio.to_thread(_warmup)

    async def detect_text_regions(self, frame: np.ndarray) -> list[BoundingBox]:
        """
        Input:
            frame (np.ndarray):
                RGB frame array.

        Processing:
            1. Execute RapidOCR detection-only stage (`use_rec=False`) in a worker thread.
            2. Convert returned polygon coordinates into axis-aligned `BoundingBox` items.

        Output:
            list[BoundingBox]:
                Detected text region bounds in `frame` coordinates.

        Edge Cases Considered:
            - Returns empty list when frame is blank or detector returns None.
        """
        h, w = frame.shape[:2]

        def _run_det() -> list[BoundingBox]:
            """
            Input:
                None.

            Processing:
                1. Run detection-only ONNX model safely under `_lock`.

            Output:
                list[BoundingBox]:
                    Clamped text bounding boxes.

            Edge Cases Considered:
                - Skips malformed boxes safely.
            """
            eng = self._ensure_engine()
            with self._lock:
                raw, _ = eng(frame, use_det=True, use_cls=False, use_rec=False)
            boxes: list[BoundingBox] = []
            if not raw:
                return boxes
            for poly in raw:
                xs = [int(pt[0]) for pt in poly]
                ys = [int(pt[1]) for pt in poly]
                x1, x2 = max(0, min(xs)), min(w, max(xs))
                y1, y2 = max(0, min(ys)), min(h, max(ys))
                if x2 > x1 and y2 > y1:
                    boxes.append(BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2))
            return boxes

        return await asyncio.to_thread(_run_det)

    async def recognize_text_regions(
        self,
        frame: np.ndarray,
        regions: list[BoundingBox],
    ) -> list[OCRRegionResult]:
        """
        Input:
            frame (np.ndarray):
                Source RGB image.
            regions (list[BoundingBox]):
                Target changed or detected boxes in `frame` coordinates.

        Processing:
            1. Crop each valid region from `frame`.
            2. Run RapidOCR on each crop with `use_cls=self._config.use_angle_cls`
               (disabled by default for upright screens).
            3. Shift crop-relative bounding boxes back into original frame coordinates.

        Output:
            list[OCRRegionResult]:
                Recognized text regions mapped to original frame space.

        Edge Cases Considered:
            - Skips zero-area or out-of-bounds boxes without crashing.
            - Preserves original region coordinates even when a crop holds multiple lines.
        """
        if not regions:
            return []
        h, w = frame.shape[:2]

        def _run_rec() -> list[OCRRegionResult]:
            """
            Input:
                None.

            Processing:
                1. Execute OCR over each cropped bounding box under `_lock`.

            Output:
                list[OCRRegionResult]:
                    Extracted text results with frame-relative coordinates.

            Edge Cases Considered:
                - Empty recognition outputs are omitted cleanly.
            """
            eng = self._ensure_engine()
            out: list[OCRRegionResult] = []
            for box in regions:
                x1, y1 = max(0, min(w, box.x1)), max(0, min(h, box.y1))
                x2, y2 = max(0, min(w, box.x2)), max(0, min(h, box.y2))
                if x2 - x1 < 4 or y2 - y1 < 4:
                    continue
                crop = frame[y1:y2, x1:x2]
                with self._lock:
                    raw, _ = eng(crop, use_cls=self._config.use_angle_cls)
                if not raw:
                    continue
                for entry in raw:
                    poly, text_val, conf_val = entry[0], str(entry[1]).strip(), float(entry[2])
                    if not text_val:
                        continue
                    pxs = [int(pt[0]) + x1 for pt in poly]
                    pys = [int(pt[1]) + y1 for pt in poly]
                    out.append(
                        OCRRegionResult(
                            bbox=BoundingBox(
                                x1=max(0, min(pxs)),
                                y1=max(0, min(pys)),
                                x2=min(w, max(pxs)),
                                y2=min(h, max(pys)),
                            ),
                            text=text_val,
                            detection_confidence=round(conf_val, 3),
                            recognition_confidence=round(conf_val, 3),
                        )
                    )
            return out

        return await asyncio.to_thread(_run_rec)

    async def extract_text(
        self,
        frame: np.ndarray,
        regions: list[BoundingBox] | None = None,
    ) -> list[OCRRegionResult]:
        """
        Input:
            frame (np.ndarray):
                Source RGB image.
            regions (list[BoundingBox] | None):
                Optional regions for incremental OCR; full frame when None.

        Processing:
            1. If `regions` is supplied, call `recognize_text_regions`.
            2. Otherwise run full-frame RapidOCR with `use_cls=self._config.use_angle_cls`.

        Output:
            list[OCRRegionResult]:
                Recognized text regions in original frame coordinates.

        Edge Cases Considered:
            - Propagates genuine provider errors instead of silently falling back to mock.
        """
        if regions is not None:
            return await self.recognize_text_regions(frame, regions)

        h, w = frame.shape[:2]

        def _run_full() -> list[OCRRegionResult]:
            """
            Input:
                None.

            Processing:
                1. Execute full-frame OCR under `_lock`.

            Output:
                list[OCRRegionResult]:
                    All recognized text boxes.

            Edge Cases Considered:
                - Returns empty list cleanly when no text appears in the frame.
            """
            eng = self._ensure_engine()
            with self._lock:
                raw, _ = eng(frame, use_cls=self._config.use_angle_cls)
            out: list[OCRRegionResult] = []
            if not raw:
                return out
            for entry in raw:
                poly, text_val, conf_val = entry[0], str(entry[1]).strip(), float(entry[2])
                if not text_val:
                    continue
                pxs = [int(pt[0]) for pt in poly]
                pys = [int(pt[1]) for pt in poly]
                out.append(
                    OCRRegionResult(
                        bbox=BoundingBox(
                            x1=max(0, min(pxs)),
                            y1=max(0, min(pys)),
                            x2=min(w, max(pxs)),
                            y2=min(h, max(pys)),
                        ),
                        text=text_val,
                        detection_confidence=round(conf_val, 3),
                        recognition_confidence=round(conf_val, 3),
                    )
                )
            return out

        return await asyncio.to_thread(_run_full)

    async def health_check(self) -> dict[str, Any]:
        """
        Input:
            None.

        Processing:
            1. Return current initialization state and tuning parameters.

        Output:
            dict[str, Any]:
                Health metadata dictionary.

        Edge Cases Considered:
            - Reports `initialized=False` before first load without forcing model init.
        """
        return {
            "provider": self.provider_name,
            "model_version": self.model_version,
            "initialized": self.initialized,
            "init_latency_ms": self.init_latency_ms,
            "det_limit_side_len": self._config.det_limit_side_len,
            "use_angle_cls": self._config.use_angle_cls,
        }

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Release cached ONNX engine reference.

        Output:
            None.

        Edge Cases Considered:
            - Idempotent when closed multiple times.
        """
        with self._lock:
            self._engine = None
            self.initialized = False


class MockOCRProvider:
    """Explicit deterministic OCR test double (never activated silently in live mode)."""

    provider_name = "MockOCRProvider (TEST ONLY)"
    model_version = "mock-1.0"

    def __init__(
        self,
        canned_results: list[OCRRegionResult] | None = None,
        should_fail: bool = False,
        delay_seconds: float = 0.0,
    ) -> None:
        """
        Input:
            canned_results (list[OCRRegionResult] | None):
                Deterministic OCR results returned by tests.
            should_fail (bool):
                When True, raises `RuntimeError` to test explicit failure handling.
            delay_seconds (float):
                Optional artificial delay for async/concurrency tests.

        Processing:
            1. Store fixtures and call counters.

        Output:
            None.

        Edge Cases Considered:
            - Tracks exact invocation counts for verifying cache hit rate and OCR skipping.
        """
        self._canned = canned_results or []
        self._should_fail = should_fail
        self._delay_seconds = delay_seconds
        self.call_count: int = 0
        self.detect_calls: int = 0
        self.recognize_calls: int = 0
        self.initialized: bool = False

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Mark mock provider initialized (or raise if configured to fail).

        Output:
            None.

        Edge Cases Considered:
            - Simulates initialization failure when `should_fail=True`.
        """
        if self._should_fail:
            raise RuntimeError("Simulated OCR provider initialization failure.")
        self.initialized = True

    async def detect_text_regions(self, frame: np.ndarray) -> list[BoundingBox]:
        """
        Input:
            frame (np.ndarray):
                Input image (unused by deterministic mock).

        Processing:
            1. Increment `detect_calls` and return canned bounding boxes.

        Output:
            list[BoundingBox]:
                Bounding boxes from `canned_results`.

        Edge Cases Considered:
            - Raises `RuntimeError` when `should_fail=True`.
        """
        self.detect_calls += 1
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._should_fail:
            raise RuntimeError("Simulated OCR detection failure.")
        return [r.bbox for r in self._canned]

    async def recognize_text_regions(
        self,
        frame: np.ndarray,
        regions: list[BoundingBox],
    ) -> list[OCRRegionResult]:
        """
        Input:
            frame (np.ndarray):
                Input image (unused by deterministic mock).
            regions (list[BoundingBox]):
                Regions requested for recognition.

        Processing:
            1. Increment counters and return canned results overlapping `regions`.

        Output:
            list[OCRRegionResult]:
                Filtered deterministic results.

        Edge Cases Considered:
            - Returns all canned results when `regions` is empty only if none specified.
        """
        self.call_count += 1
        self.recognize_calls += 1
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._should_fail:
            raise RuntimeError("Simulated OCR recognition failure.")
        if not regions:
            return []
        matched: list[OCRRegionResult] = []
        for item in self._canned:
            for reg in regions:
                overlaps = not (
                    item.bbox.x2 < reg.x1
                    or reg.x2 < item.bbox.x1
                    or item.bbox.y2 < reg.y1
                    or reg.y2 < item.bbox.y1
                )
                if overlaps:
                    matched.append(item.model_copy())
                    break
        return matched

    async def extract_text(
        self,
        frame: np.ndarray,
        regions: list[BoundingBox] | None = None,
    ) -> list[OCRRegionResult]:
        """
        Input:
            frame (np.ndarray):
                Input image.
            regions (list[BoundingBox] | None):
                Optional target regions.

        Processing:
            1. Return filtered results when `regions` is supplied; otherwise all canned entries.

        Output:
            list[OCRRegionResult]:
                Deterministic OCR results.

        Edge Cases Considered:
            - Explicitly fails when `should_fail=True`.
        """
        if regions is not None:
            return await self.recognize_text_regions(frame, regions)
        self.call_count += 1
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        if self._should_fail:
            raise RuntimeError("Simulated OCR extraction failure.")
        return [r.model_copy() for r in self._canned]

    async def health_check(self) -> dict[str, Any]:
        """
        Input:
            None.

        Processing:
            1. Return explicit mock health status.

        Output:
            dict[str, Any]:
                Status dict marking `is_mock=True`.

        Edge Cases Considered:
            - Clearly distinguishes mock test double from real providers.
        """
        return {
            "provider": self.provider_name,
            "model_version": self.model_version,
            "initialized": self.initialized,
            "is_mock": True,
        }

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Mark provider uninitialized.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke repeatedly.
        """
        self.initialized = False
