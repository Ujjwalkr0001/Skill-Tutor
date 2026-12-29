"""Regression tests for HV-012: curriculum localization into selected language."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import BaseModel

from backend.app.modules.m12_checkpoint3.curriculum_localizer import localize_curriculum_plan


class _Step(BaseModel):
    step_id: str
    instruction: str


class _Task(BaseModel):
    task_id: str
    steps: list[_Step]


class _Lesson(BaseModel):
    lesson_id: str
    title: str
    learning_objective: str
    practical_tasks: list[_Task]


class _Module(BaseModel):
    module_id: str
    title: str
    objective: str
    lessons: list[_Lesson]


class _Plan(BaseModel):
    target_skill: str
    modules: list[_Module]


def _sample_plan() -> _Plan:
    return _Plan(
        target_skill="Microsoft Excel basics",
        modules=[
            _Module(
                module_id="mod_1",
                title="Excel — Foundations",
                objective="Master core foundational competencies.",
                lessons=[
                    _Lesson(
                        lesson_id="les_1_1",
                        title="basic spreadsheet operations",
                        learning_objective="Learn cells, rows, and columns.",
                        practical_tasks=[
                            _Task(
                                task_id="task_1_1",
                                steps=[
                                    _Step(
                                        step_id="S1_1_1",
                                        instruction="Select cell A1 and enter a label.",
                                    )
                                ],
                            )
                        ],
                    )
                ],
            )
        ],
    )


def _fake_settings(has_key: bool = True) -> SimpleNamespace:
    key = SimpleNamespace(get_secret_value=lambda: "test-key") if has_key else None
    return SimpleNamespace(sarvam_api_key=key, sarvam_text_model="sarvam-105b-conversations")


@pytest.mark.asyncio
async def test_english_skips_llm_call() -> None:
    plan = _sample_plan()
    with patch(
        "backend.app.modules.m12_checkpoint3.curriculum_localizer.generate_sarvam_reasoning_response",
        new_callable=AsyncMock,
    ) as mock_llm:
        out = await localize_curriculum_plan(plan, "en-IN", _fake_settings())
    mock_llm.assert_not_awaited()
    assert out.modules[0].lessons[0].title == "basic spreadsheet operations"


@pytest.mark.asyncio
async def test_gujarati_localizes_titles_objectives_and_steps() -> None:
    plan = _sample_plan()
    fake_json = json.dumps(
        {
            "modules": {
                "mod_1": {
                    "title": "Excel — મૂળભૂત બાબતો",
                    "objective": "મૂળભૂત કૌશલ્યો શીખો.",
                }
            },
            "lessons": {
                "les_1_1": {
                    "title": "મૂળભૂત સ્પ્રેડશીટ ક્રિયાઓ",
                    "learning_objective": "સેલ, રો અને કોલમ સમજો.",
                }
            },
            "steps": {
                "S1_1_1": "સેલ A1 પસંદ કરો અને લેબલ દાખલ કરો.",
            },
        },
        ensure_ascii=False,
    )
    with patch(
        "backend.app.modules.m12_checkpoint3.curriculum_localizer.generate_sarvam_reasoning_response",
        new_callable=AsyncMock,
        return_value=(f"```json\n{fake_json}\n```", 120.0),
    ):
        out = await localize_curriculum_plan(plan, "gu-IN", _fake_settings())

    assert out.modules[0].module_id == "mod_1"
    assert out.modules[0].title == "Excel — મૂળભૂત બાબતો"
    assert out.modules[0].lessons[0].lesson_id == "les_1_1"
    assert out.modules[0].lessons[0].title == "મૂળભૂત સ્પ્રેડશીટ ક્રિયાઓ"
    assert out.modules[0].lessons[0].learning_objective == "સેલ, રો અને કોલમ સમજો."
    assert out.modules[0].lessons[0].practical_tasks[0].steps[0].instruction == (
        "સેલ A1 પસંદ કરો અને લેબલ દાખલ કરો."
    )


@pytest.mark.asyncio
async def test_invalid_json_falls_back_safely() -> None:
    plan = _sample_plan()
    with patch(
        "backend.app.modules.m12_checkpoint3.curriculum_localizer.generate_sarvam_reasoning_response",
        new_callable=AsyncMock,
        return_value=("not valid json", 50.0),
    ):
        out = await localize_curriculum_plan(plan, "hi-IN", _fake_settings())
    assert out.modules[0].lessons[0].title == "basic spreadsheet operations"
