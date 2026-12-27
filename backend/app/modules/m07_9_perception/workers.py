"""Non-blocking asynchronous perception worker with bounded latest-frame-wins backpressure."""

from __future__ import annotations

import asyncio
import contextlib

import numpy as np

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.frames import LatestFrameBuffer
from backend.app.modules.m07_9_perception.incremental_ocr import IncrementalOCREngine
from backend.app.modules.m07_9_perception.schemas import (
    AggregatedObservedState,
    VisualFrame,
)
from backend.app.modules.m07_9_perception.state import ObservedStateAggregator


class AsyncPerceptionPipeline:
    """Decouples frame ingestion and OCR workers from the real-time voice loop."""

    def __init__(
        self,
        ocr_engine: IncrementalOCREngine,
        aggregator: ObservedStateAggregator,
        config: PerceptionConfig,
    ) -> None:
        """
        Input:
            ocr_engine (IncrementalOCREngine):
                Incremental screen and camera-aware OCR engine.
            aggregator (ObservedStateAggregator):
                Freshness-aware state merger with stale-result rejection.
            config (PerceptionConfig):
                Queue capacity and backpressure configuration.

        Processing:
            1. Initialize bounded `LatestFrameBuffer`, wakeup event, and worker handle.

        Output:
            None.

        Edge Cases Considered:
            - Drops intermediate pending frames rather than building unbounded latency queues.
        """
        self._ocr_engine = ocr_engine
        self._aggregator = aggregator
        self._buffer = LatestFrameBuffer(max_size=config.max_pending_frames)
        self._wakeup = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._running: bool = False
        self.processed_frames: int = 0
        self.latest_states: dict[str, AggregatedObservedState] = {}

    async def start(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Spawn background asyncio worker task if not already running.

        Output:
            None.

        Edge Cases Considered:
            - Idempotent when called multiple times.
        """
        if self._running:
            return
        self._running = True
        self._worker_task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Signal loop shutdown, wake worker, and await clean cancellation.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke even if `start()` was never called.
        """
        self._running = False
        self._wakeup.set()
        if self._worker_task is not None:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
            self._worker_task = None

    def submit_frame(self, meta: VisualFrame, image: np.ndarray) -> None:
        """
        Input:
            meta (VisualFrame):
                Provenance metadata for the incoming frame.
            image (np.ndarray):
                RGB image array.

        Processing:
            1. Push frame into the bounded latest-frame-wins buffer without blocking.
            2. Signal the background worker event.

        Output:
            None.

        Edge Cases Considered:
            - Never awaits OCR or blocks the FastAPI event loop or voice listener.
        """
        self._buffer.push(meta, image)
        self._wakeup.set()

    async def _run_loop(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Wait for new frames on `_wakeup`.
            2. Pop only the latest frame (dropping older queued frames).
            3. Run incremental OCR off the voice path and commit via `aggregator`.

        Output:
            None.

        Edge Cases Considered:
            - Stale worker results arriving out of order are rejected by `aggregator`.
        """
        while self._running:
            await self._wakeup.wait()
            self._wakeup.clear()
            while self._running:
                item = self._buffer.pop_latest()
                if item is None:
                    break
                meta, image = item
                obs, regions = await self._ocr_engine.process_frame(meta, image)
                agg, accepted = self._aggregator.apply_observation(obs, regions=regions)
                if accepted:
                    self.latest_states[meta.session_id] = agg
                self.processed_frames += 1

    def telemetry(self) -> dict[str, int | bool]:
        """
        Input:
            None.

        Processing:
            1. Return live worker health and backpressure counters.

        Output:
            dict[str, int | bool]:
                Worker metrics (`running`, `processed_frames`, `dropped_frames`).

        Edge Cases Considered:
            - Reflects actual dropped frames under bursty camera/screen capture.
        """
        return {
            "running": self._running,
            "processed_frames": self.processed_frames,
            "dropped_frames": self._buffer.dropped_count,
        }
