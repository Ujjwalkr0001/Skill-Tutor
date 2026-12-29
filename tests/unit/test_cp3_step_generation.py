"""Regression checks for lesson starts when the teaching language differs from source text."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from backend.app.modules.m11_curriculum_planning.schemas import LessonSpec
from backend.app.modules.m12_checkpoint3.lesson_runtime import generate_teaching_steps_llm


def _mock_model(monkeypatch: pytest.MonkeyPatch, step: dict[str, object]) -> list[dict[str, object]]:
    calls: list[dict[str, object]] = []

    class Response:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict[str, object]:
            return {"choices": [{"message": {"content": json.dumps([step], ensure_ascii=False)}}]}

    class Client:
        def __init__(self, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> Client:
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def post(self, url: str, **kwargs: object) -> Response:
            calls.append({"url": url, **kwargs})
            return Response()

    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    return calls


def _lesson() -> LessonSpec:
    return LessonSpec(
        lesson_id="chart_1",
        title="Create a chart",
        learning_objective="Create and format a chart from selected data",
    )


def _step(**changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "objective": "डेटा से ग्राफ बनाना",
        "instruction": "चलिए, चुने हुए डेटा का ग्राफ बनाते हैं।",
        "required_action": "सेल चुनकर ग्राफ जोड़ें",
        "visible_target_description": "ऊपर ग्राफ विकल्प",
        "expected_pre_state": "तालिका में डेटा है",
        "expected_post_state": "ग्राफ दिखाई देता है",
        "observable_completion_conditions": ["ग्राफ दिखाई देता है"],
        "corrective_guidance": "डेटा चुनकर दोबारा कोशिश करें।",
    }
    value.update(changes)
    return value


def test_hindi_steps_start_after_inconclusive_english_word_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_model(monkeypatch, _step())

    steps, limitations = asyncio.run(
        generate_teaching_steps_llm(
            target_skill="data visualization",
            lesson=_lesson(),
            educational_context="chart evidence",
            teaching_mode="SCREEN_INTERACTIVE",
            language="hi-IN",
            proficiency="beginner",
        )
    )

    assert len(calls) == 2  # First generation and one lesson-scoped repair.
    assert len(steps) == 1
    assert steps[0].expected_post_state == "ग्राफ दिखाई देता है"
    assert any("across languages" in limitation for limitation in limitations)


def test_unrelated_english_steps_still_fail_after_repair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_model(
        monkeypatch,
        _step(
            objective="Practice a song",
            instruction="Play a tune.",
            required_action="Tune the guitar",
            visible_target_description="A guitar string",
            expected_pre_state="Guitar is ready",
            expected_post_state="Song is ready",
            observable_completion_conditions=["Song is played"],
        ),
    )

    with pytest.raises(ValueError, match="Could not generate checkable steps"):
        asyncio.run(
            generate_teaching_steps_llm(
                target_skill="data visualization",
                lesson=_lesson(),
                educational_context="chart evidence",
                teaching_mode="SCREEN_INTERACTIVE",
                language="en-IN",
                proficiency="beginner",
            )
        )

    assert len(calls) == 2
