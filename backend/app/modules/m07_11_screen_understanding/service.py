"""Orchestration service enforcing strict on-demand end-of-utterance Gemma 4 inference."""

from __future__ import annotations

import threading
import time
from typing import Protocol

from backend.app.core.exceptions import ProviderError
from backend.app.modules.m07_11_screen_understanding.config import ScreenUnderstandingConfig
from backend.app.modules.m07_11_screen_understanding.enums import (
    GemmaRejectionReason,
    ReasoningRoute,
)
from backend.app.modules.m07_11_screen_understanding.guards import (
    GemmaBudgetGuard,
    LatestFrameStore,
    VisualObservationCache,
)
from backend.app.modules.m07_11_screen_understanding.routing import (
    ScreenUnderstandingRouter,
    is_visual_question,
)
from backend.app.modules.m07_11_screen_understanding.schemas import (
    EndOfUtteranceRequest,
    GemmaVisualResult,
    ScreenState,
    ScreenUnderstandingPlan,
    UsageMetrics,
    VisualObservationCacheEntry,
)


class VisionInferenceClient(Protocol):
    """Minimal protocol satisfied by `SarvamGemmaVisionProvider` and explicit test doubles."""

    async def answer_visual_question(
        self,
        image_bytes: bytes,
        question: str,
        learning_objective: str = "",
        expected_action: str = "",
        uia_context: str = "",
        language: str = "hi-IN",
    ) -> GemmaVisualResult:
        """
        Input:
            image_bytes (bytes): Single latest frame bytes.
            question (str): Finalized learner question.
            learning_objective (str): Concise objective text.
            expected_action (str): Expected learner action.
            uia_context (str): Optional UI Automation summary.
            language (str): Preferred language code.

        Processing:
            1. Execute one vision inference request.

        Output:
            GemmaVisualResult: Structured validated visual understanding result.

        Edge Cases Considered:
            - Raises `ProviderError` on timeout/failure (never silently mocks).
        """
        ...


class ScreenUnderstandingService:
    """Enforces zero background Gemma calls and single-image end-of-utterance execution."""

    def __init__(
        self,
        config: ScreenUnderstandingConfig | None = None,
        vision_client: VisionInferenceClient | None = None,
    ) -> None:
        """
        Input:
            config (ScreenUnderstandingConfig | None):
                Optional policy & budget config override.
            vision_client (VisionInferenceClient | None):
                Optional live `SarvamGemmaVisionProvider` or explicit test double.

        Processing:
            1. Initialize frame buffer, cache, budget guard, router, and usage counters.

        Output:
            None.

        Edge Cases Considered:
            - Never silently instantiates a mock vision provider.
        """
        self.config = config or ScreenUnderstandingConfig()
        self.vision_client = vision_client
        self.frames = LatestFrameStore()
        self.cache = VisualObservationCache(enabled=self.config.gemma_visual_cache_enabled)
        self.budget = GemmaBudgetGuard(self.config)
        self.router = ScreenUnderstandingRouter()
        self._lock = threading.Lock()
        self._states: dict[str, ScreenState] = {}
        self.metrics = UsageMetrics()

    def update_local_frame(
        self,
        session_id: str,
        image_bytes: bytes,
        source_id: str = "default_source",
        source_generation: int = 1,
        width: int = 0,
        height: int = 0,
        captured_at: float | None = None,
    ) -> None:
        """
        Input:
            session_id (str): Active learner session ID.
            image_bytes (bytes): Latest locally captured frame bytes.
            source_id (str): Capture source ID.
            source_generation (int): Active source generation.
            width (int): Optional frame width.
            height (int): Optional frame height.
            captured_at (float | None): Optional timestamp override.

        Processing:
            1. Replace the session's latest frame in memory ONLY.
            2. Increment `total_frames_captured` — NEVER calls Gemma or encodes Base64!

        Output:
            None.

        Edge Cases Considered:
            - Switching sources/tabs silently 100 times triggers exactly 0 Gemma calls.
        """
        prev = self.frames.get_fresh(session_id, max_age_seconds=1e9)
        stored = self.frames.put_frame(
            session_id=session_id,
            image_bytes=image_bytes,
            source_id=source_id,
            source_generation=source_generation,
            width=width,
            height=height,
            captured_at=captured_at,
        )
        with self._lock:
            self.metrics.total_frames_captured += 1
            if prev is None or prev.content_hash != stored.content_hash:
                self.metrics.total_screen_changes += 1

    def update_local_screen_state(self, state: ScreenState) -> None:
        """
        Input:
            state (ScreenState):
                Fresh local UI Automation or cached OCR state.

        Processing:
            1. Reject outdated states with lower `source_generation` or `state_version`.
            2. Store accepted state for fast deterministic matching — ZERO Gemma calls.

        Output:
            None.

        Edge Cases Considered:
            - Old observations can never overwrite a newer valid `ScreenState`.
        """
        with self._lock:
            curr = self._states.get(state.session_id)
            if curr is not None:
                if state.source_generation < curr.source_generation:
                    return
                if (
                    state.source_generation == curr.source_generation
                    and state.state_version < curr.state_version
                ):
                    return
            self._states[state.session_id] = state

    async def handle_end_of_utterance(
        self,
        request: EndOfUtteranceRequest,
        now_s: float | None = None,
    ) -> dict[str, object]:
        """
        Input:
            request (EndOfUtteranceRequest):
                Learner utterance emitted by the existing voice end-of-turn pipeline.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Validate utterance is finalized and permission is active.
            2. Retrieve latest fresh local frame and current `ScreenState`.
            3. Run `ScreenUnderstandingRouter.select_route()`.
            4. On `LOCAL_DETERMINISTIC` / `BYPASS_NON_VISUAL`, return immediately (0 Gemma).
            5. On `GEMMA_VISION_ON_DEMAND`, check visual cache -> enforce budget & dedup
               -> invoke `vision_client` at most ONCE with 1 image (no auto-retry!).
            6. On provider error/timeout, return explicit honest failure (no mock!).

        Output:
            dict[str, object]:
                Route plan, instruction/result, cache/budget metadata, and usage counters.

        Edge Cases Considered:
            - Duplicate `utterance_id` prevents double billing.
            - Budget exhaustion returns `SESSION_BUDGET_EXHAUSTED` / `DAILY_BUDGET_EXHAUSTED`.
            - Provider timeout does NOT retry automatically.
        """
        if request.is_finalized:
            with self._lock:
                self.metrics.total_completed_utterances += 1
                if is_visual_question(request.transcript):
                    self.metrics.visual_questions_count += 1

        frame = self.frames.get_fresh(
            request.session_id,
            max_age_seconds=self.config.frame_fresh_window_seconds,
            now_s=now_s,
        )
        screen_state = self._states.get(request.session_id)
        plan, proc_match = self.router.select_route(
            request=request,
            screen_state=screen_state,
            has_fresh_frame=frame is not None,
        )

        if not plan.gemma_allowed:
            with self._lock:
                self.metrics.gemma_requests_skipped += 1
            return {
                "plan": plan.model_dump(mode="json"),
                "procedural_match": proc_match.model_dump(mode="json"),
                "instruction": proc_match.next_instruction,
                "gemma_called": False,
                "visual_result": None,
            }

        assert frame is not None
        step_id = proc_match.active_step_id or (request.steps[0].step_id if request.steps else "")
        cached = self.cache.lookup(
            session_id=request.session_id,
            source_id=frame.source_id,
            source_generation=frame.source_generation,
            frame_hash=frame.content_hash,
            learning_step_id=step_id,
        )
        if cached is not None:
            with self._lock:
                self.metrics.gemma_cache_hits += 1
                self.metrics.gemma_requests_skipped += 1
            return {
                "plan": ScreenUnderstandingPlan(
                    route=ReasoningRoute.GEMMA_VISION_ON_DEMAND,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.CACHE_HIT,
                    reason_codes=["VISUAL_CACHE_HIT_ZERO_API_CALL"],
                ).model_dump(mode="json"),
                "procedural_match": proc_match.model_dump(mode="json"),
                "instruction": cached.visual_result.spoken_instruction,
                "gemma_called": False,
                "visual_result": cached.visual_result.model_dump(mode="json"),
            }

        reason = self.budget.reserve(request.session_id, request.utterance_id)
        if reason != GemmaRejectionReason.NONE:
            with self._lock:
                self.metrics.gemma_requests_skipped += 1
                if reason == GemmaRejectionReason.DUPLICATE_UTTERANCE_ID:
                    self.metrics.gemma_duplicate_requests_prevented += 1
                else:
                    self.metrics.gemma_budget_rejections += 1
            return {
                "plan": ScreenUnderstandingPlan(
                    route=ReasoningRoute.UNAVAILABLE_INSUFFICIENT_EVIDENCE,
                    gemma_allowed=False,
                    rejection_reason=reason,
                    reason_codes=[reason.value],
                ).model_dump(mode="json"),
                "procedural_match": proc_match.model_dump(mode="json"),
                "instruction": "",
                "gemma_called": False,
                "visual_result": None,
            }

        if self.vision_client is None:
            return {
                "plan": ScreenUnderstandingPlan(
                    route=ReasoningRoute.UNAVAILABLE_INSUFFICIENT_EVIDENCE,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.NO_FRESH_FRAME,
                    reason_codes=["VISION_CLIENT_NOT_CONFIGURED"],
                ).model_dump(mode="json"),
                "procedural_match": proc_match.model_dump(mode="json"),
                "instruction": "",
                "gemma_called": False,
                "visual_result": None,
            }

        uia_summary = ""
        if screen_state is not None:
            uia_summary = (
                f"app={screen_state.application_name or 'unknown'}, "
                f"tab={screen_state.active_tab or 'unknown'}, "
                f"selected={screen_state.selected_elements[:5]}"
            )

        with self._lock:
            self.metrics.gemma_requests_dispatched += 1

        try:
            result = await self.vision_client.answer_visual_question(
                image_bytes=frame.image_bytes,
                question=request.transcript,
                learning_objective=request.learning_objective,
                expected_action=request.expected_action,
                uia_context=uia_summary,
                language=request.language,
            )
        except ProviderError as exc:
            # NO automatic retry on timeout/failure to protect API credits!
            return {
                "plan": plan.model_dump(mode="json"),
                "procedural_match": proc_match.model_dump(mode="json"),
                "instruction": "",
                "gemma_called": True,
                "error": exc.message,
                "error_code": exc.error_code,
                "visual_result": None,
            }

        with self._lock:
            self.metrics.gemma_input_tokens += result.prompt_tokens
            self.metrics.gemma_output_tokens += result.completion_tokens
            self.metrics.gemma_last_latency_ms = result.latency_ms

        self.cache.store(
            VisualObservationCacheEntry(
                session_id=request.session_id,
                source_id=frame.source_id,
                source_generation=frame.source_generation,
                frame_id=frame.frame_id,
                frame_hash=frame.content_hash,
                screen_state_version=screen_state.state_version if screen_state else 0,
                visual_result=result,
                question_context=request.transcript,
                learning_step_id=step_id,
                created_at=time.time(),
            )
        )
        return {
            "plan": plan.model_dump(mode="json"),
            "procedural_match": proc_match.model_dump(mode="json"),
            "instruction": result.spoken_instruction,
            "gemma_called": True,
            "visual_result": result.model_dump(mode="json"),
        }

    def revoke_permission_or_end_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Session ID whose permission was revoked or call ended.

        Processing:
            1. Purge latest frame buffer, visual observation cache, local state,
               and session dedup sets immediately.

        Output:
            None.

        Edge Cases Considered:
            - Guarantees zero cloud calls or residual private frames after revocation.
        """
        self.frames.clear_session(session_id)
        self.cache.clear_session(session_id)
        self.budget.clear_session(session_id)
        with self._lock:
            self._states.pop(session_id, None)
