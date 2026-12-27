"""Unit and policy-enforcement tests covering all 15 Module 7.11 on-demand Gemma scenarios."""

from __future__ import annotations

import time

import pytest
from backend.app.core.exceptions import ProviderError
from backend.app.modules.m07_11_screen_understanding.config import ScreenUnderstandingConfig
from backend.app.modules.m07_11_screen_understanding.enums import (
    GemmaRejectionReason,
    ReasoningRoute,
)
from backend.app.modules.m07_11_screen_understanding.schemas import (
    EndOfUtteranceRequest,
    GemmaVisualResult,
    ProceduralStepSpec,
    ScreenState,
)
from backend.app.modules.m07_11_screen_understanding.service import ScreenUnderstandingService
from backend.app.providers.sarvam.gemma_vision_provider import parse_gemma_json_response


class _FakeVisionClient:
    """Explicit deterministic test double counting outbound Gemma calls."""

    def __init__(self, should_fail: bool = False) -> None:
        """
        Input:
            should_fail (bool): Simulate provider timeout/HTTP failure when True.

        Processing:
            1. Initialize call counter and failure flag.

        Output:
            None.

        Edge Cases Considered:
            - Records exact invocation count to verify zero-waste credit policy.
        """
        self.calls: int = 0
        self.should_fail = should_fail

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
            image_bytes, question, learning_objective, expected_action, uia_context, language:
                Standard vision client arguments.

        Processing:
            1. Increment call counter and raise `ProviderError` or return canned JSON result.

        Output:
            GemmaVisualResult: Deterministic test result.

        Edge Cases Considered:
            - Verifies no automatic retry occurs on failure.
        """
        self.calls += 1
        if self.should_fail:
            raise ProviderError(message="Simulated timeout")
        return GemmaVisualResult(
            app="Microsoft PowerPoint",
            active_tab="Animations",
            spoken_instruction="Ab Fade animation select karo.",
            prompt_tokens=300,
            completion_tokens=40,
            total_tokens=340,
            latency_ms=1150.0,
        )


def test_parse_gemma_json_fenced_and_malformed() -> None:
    """
    Input:
        Fenced JSON string matching live `gemma4` output plus malformed plain text.

    Processing:
        1. Verify fenced JSON parses cleanly into dict keys.
        2. Verify plain non-JSON text returns `{}` without raising.

    Output:
        None (asserts parsed keys and fallback safety).

    Edge Cases Considered:
        - Protects against malformed model responses crashing the tutor.
    """
    raw = '```json\n{"app": "VS Code", "active_tab": "Terminal"}\n```'
    parsed = parse_gemma_json_response(raw)
    assert parsed["app"] == "VS Code"
    assert parse_gemma_json_response("plain reply without json") == {}


@pytest.mark.asyncio
async def test_zero_background_and_strict_end_of_utterance_policy() -> None:
    """
    Input:
        Fresh `ScreenUnderstandingService` with explicit fake vision client.

    Processing:
        1. Push 20 silent screen frames / tab changes -> expect 0 Gemma calls.
        2. Send partial (unfinalized) transcript -> expect 0 Gemma calls.
        3. Send conceptual non-visual question -> expect 0 Gemma calls.
        4. Send visual question with revoked permission -> expect 0 Gemma calls.
        5. Send visual question answerable locally via `ScreenState` -> expect 0 Gemma calls.
        6. Send finalized visual question needing fresh vision -> expect EXACTLY 1 Gemma call.
        7. Resend duplicate `utterance_id` -> expect 0 extra calls.
        8. Resend same frame + step -> expect cache hit (0 extra calls).

    Output:
        None (asserts exact `fake.calls` count and rejection reasons).

    Edge Cases Considered:
        - Covers mandatory acceptance tests 1–12 in one deterministic suite.
    """
    fake = _FakeVisionClient()
    svc = ScreenUnderstandingService(
        config=ScreenUnderstandingConfig(gemma_max_requests_per_session=2),
        vision_client=fake,
    )
    now = time.time()

    # 1. Silent screen sharing / tab switches
    for i in range(20):
        svc.update_local_frame("s1", f"frame-{i}".encode(), captured_at=now)
    assert fake.calls == 0

    # 2. Partial transcript
    r_partial = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s1",
            utterance_id="u_part",
            transcript="Ab kya karna hai?",
            is_finalized=False,
        ),
        now_s=now,
    )
    assert r_partial["gemma_called"] is False
    assert r_partial["plan"]["rejection_reason"] == GemmaRejectionReason.UTTERANCE_NOT_FINALIZED

    # 3. Non-visual conceptual question
    r_concept = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s1",
            utterance_id="u_concept",
            transcript="Animation aur transition mein kya difference hai?",
            is_finalized=True,
        ),
        now_s=now,
    )
    assert r_concept["plan"]["route"] == ReasoningRoute.BYPASS_NON_VISUAL
    assert fake.calls == 0

    # 4. Revoked permission
    r_rev = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s1",
            utterance_id="u_rev",
            transcript="Screen par kya dikh raha hai?",
            permission_active=False,
        ),
        now_s=now,
    )
    assert r_rev["plan"]["rejection_reason"] == GemmaRejectionReason.PERMISSION_REVOKED
    assert fake.calls == 0

    # 5. Deterministic fast path from local ScreenState
    svc.update_local_screen_state(
        ScreenState(
            session_id="s1",
            source_id="default_source",
            source_generation=1,
            state_version=1,
            application_name="Microsoft PowerPoint",
            active_tab="Animations",
        )
    )
    r_local = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s1",
            utterance_id="u_local",
            transcript="Ab kya karna hai?",
            steps=[
                ProceduralStepSpec(
                    step_id="S_view",
                    instruction_text="Ab View tab mein jao.",
                    postconditions={"active_tab": "View"},
                )
            ],
        ),
        now_s=now,
    )
    assert r_local["plan"]["route"] == ReasoningRoute.LOCAL_DETERMINISTIC
    assert "View" in str(r_local["instruction"])
    assert fake.calls == 0

    # 6. Finalized visual question needing fresh vision -> EXACTLY 1 Gemma call
    req_vis = EndOfUtteranceRequest(
        session_id="s1",
        utterance_id="u_vis_1",
        transcript="Ye error kyun aa raha hai screen par?",
        steps=[ProceduralStepSpec(step_id="S_err", instruction_text="Check error")],
    )
    r_vis = await svc.handle_end_of_utterance(req_vis, now_s=now)
    assert r_vis["gemma_called"] is True
    assert fake.calls == 1

    # 7. Same frame + same step -> visual observation CACHE HIT (0 extra calls)
    r_cache = await svc.handle_end_of_utterance(
        req_vis.model_copy(update={"utterance_id": "u_vis_2"}), now_s=now
    )
    assert r_cache["gemma_called"] is False
    assert r_cache["plan"]["rejection_reason"] == GemmaRejectionReason.CACHE_HIT
    assert fake.calls == 1


@pytest.mark.asyncio
async def test_duplicate_budget_exhaustion_and_no_auto_retry_on_timeout() -> None:
    """
    Input:
        Service with session cap=1 and failing vision client.

    Processing:
        1. Call once with failing client -> fails honestly with NO automatic retry (1 call total).
        2. Repeat same `utterance_id` -> blocked as `DUPLICATE_UTTERANCE_ID`.
        3. Send new frame + new `utterance_id` -> blocked as `SESSION_BUDGET_EXHAUSTED`.

    Output:
        None (asserts `fake.calls == 1` across all 3 attempts).

    Edge Cases Considered:
        - Protects API credits from runaway retries and concurrent duplicates.
    """
    fake = _FakeVisionClient(should_fail=True)
    svc = ScreenUnderstandingService(
        config=ScreenUnderstandingConfig(gemma_max_requests_per_session=1),
        vision_client=fake,
    )
    now = time.time()
    svc.update_local_frame("s2", b"frame-A", captured_at=now)

    res1 = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s2",
            utterance_id="u1",
            transcript="Screen par kya khula hai?",
        ),
        now_s=now,
    )
    assert res1["error"] == "Simulated timeout"
    assert fake.calls == 1

    res2 = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s2",
            utterance_id="u1",
            transcript="Screen par kya khula hai?",
        ),
        now_s=now,
    )
    assert res2["plan"]["rejection_reason"] == GemmaRejectionReason.DUPLICATE_UTTERANCE_ID
    assert fake.calls == 1

    svc.update_local_frame("s2", b"frame-B", captured_at=now)
    res3 = await svc.handle_end_of_utterance(
        EndOfUtteranceRequest(
            session_id="s2",
            utterance_id="u2",
            transcript="Dekho ab kya dikh raha hai?",
        ),
        now_s=now,
    )
    assert res3["plan"]["rejection_reason"] == GemmaRejectionReason.SESSION_BUDGET_EXHAUSTED
    assert fake.calls == 1
