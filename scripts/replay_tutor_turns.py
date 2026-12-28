"""Read-only replay of captured tutor decisions and optional live reasoning probes."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
    stream_sarvam_105b_sse,
)
from backend.app.modules.m12_checkpoint3.pedagogy import (
    build_persistent_tutor_system_prompt,
    parse_pedagogical_output,
)

ROOT = Path(__file__).resolve().parents[1]


async def replay_lesson(source: Path, live: bool) -> None:
    """
    Input:
        Original transcript and optional live reasoning evaluation.
    Processing:
        Carry session state forward across recorded utterances. Preserve captured PowerPoint
        screen labels. Use reconstructed curriculum activities where source data is missing.
    Output:
        Turn decisions, replies and objective movement for paired manual evaluation.
    Edge Cases Considered:
        Excel lacks raw prompts and frames, so no screen evidence is fabricated.
    """
    from backend.app.modules.m12_checkpoint3.language_config import resolve_language_config
    from backend.app.modules.m12_checkpoint3.lesson_runtime import (
        CompiledLessonContext,
        CompiledTeachingStep,
        TeachingSessionManager,
    )

    rows = [json.loads(line) for line in source.read_text(encoding="utf8").splitlines()]
    powerpoint = "raw_llm_output" in rows[0]
    skill = "PowerPoint" if powerpoint else "Excel"
    objectives = [
        "Recognize the workspace and ribbon",
        "Add a slide" if powerpoint else "Identify and use worksheet controls",
    ]
    if powerpoint:
        match = re.search(r"Current Objective \(1/3\): (.+)", rows[0]["user_prompt"])
        if match:
            objectives[0] = match[1]
    steps = [
        CompiledTeachingStep(
            step_id=f"les_1_1_s{i}",
            step_index=i,
            objective=objective,
            instruction=objective,
            required_action=objective,
            expected_pre_state="",
            expected_post_state=objective,
            verification_strategy="GUIDED_OBSERVATION",
            corrective_guidance="Use a different example and check the practical result.",
            next_step_id="les_1_1_s2" if i == 1 else None,
        )
        for i, objective in enumerate(objectives, 1)
    ]
    manager = TeachingSessionManager()
    session = manager.create_session(
        CompiledLessonContext(
            learner_id="replay",
            curriculum_id="fixture",
            curriculum_version=1,
            module_id="m1",
            module_index=1,
            module_title="Foundations",
            lesson_id="les_1_1",
            lesson_index=1,
            lesson_title=skill,
            target_skill=skill,
            practical_task_id="practice",
            current_step_id=steps[0].step_id,
            ordered_teaching_steps=steps,
            preferred_teaching_language="hi-IN",
            language_config=resolve_language_config("hi-IN"),
            learner_proficiency="beginner",
        )
    )
    prior_labels = []
    for i, row in enumerate(rows, 1):
        learner = row.get("transcript", row.get("utterance"))
        labels = re.findall(r"^B[0-9]+: (.+)$", row.get("user_prompt", ""), flags=re.M)
        screen = (
            row.get("user_prompt", "").partition("Snapshot:")[2].partition("Learner utterance:")[0]
        )
        seq = manager.allocate_turn_seq(session.session_id, str(i), learner)
        context = manager.build_compact_prompt_context(session.session_id, visible_labels=labels)
        changed = [label for label in labels if label not in prior_labels] if prior_labels else []
        observation = (
            f"New OCR labels: {changed[-16:]}" if labels else "Screen evidence unavailable."
        )
        prior_labels = labels
        if live:
            prompt = f"{context}\n{screen}\n{observation}\nLearner utterance: {learner}"
            raw = "".join(
                [
                    part
                    async for part in stream_sarvam_105b_sse(
                        get_settings(), build_persistent_tutor_system_prompt("Hindi"), prompt
                    )
                ]
            )
        else:
            raw = row.get("raw_llm_output") or (
                f"INTENT: {row['intent']}\nACTION: {row['action']}\n"
                f"ASSESSMENT: {row['assessment']}\nSAY: {row['reply']}"
            )
        decision = parse_pedagogical_output(raw, {})
        _, advanced = manager.apply_pedagogical_decision(
            session.session_id, decision, learner, observation, seq
        )
        print(
            json.dumps(
                {
                    "lesson": skill,
                    "turn": i,
                    "live": live,
                    "action": decision.action,
                    "intent": decision.intent,
                    "assessment": decision.assessment_status,
                    "target": decision.target_concept,
                    "advanced": advanced,
                    "reply": " ".join(step.say for step in decision.steps),
                },
                ensure_ascii=True,
            )
        )


async def replay(live: bool) -> None:
    """
    Input:
        Optional live-provider switch for a small synthetic cross-skill reasoning sample.
    Processing:
        Replay raw PowerPoint fields and reconstruct Excel fields from the saved audit.
        Optionally submit one public synthetic case per skill using the existing provider.
    Output:
        JSON records on stdout with separate replay and live observations.
    Edge Cases Considered:
        Excel has no raw model headers. Report this distinction and provider failures.
    """
    sources = [
        ROOT / "data/diag_traces/ts_0fa13876226c.jsonl",
        ROOT / "docs/evaluations/tutor-repetition-traces.jsonl",
    ]
    for source in sources:
        await replay_lesson(source, False)
        if live:
            await replay_lesson(source, True)
    if not live:
        return
    cases = json.loads(
        (ROOT / "evaluations/goldens/pedagogy_cases.json").read_text(encoding="utf8")
    )
    seen = set()
    for case in cases:
        if case["skill_key"] in seen:
            continue
        seen.add(case["skill_key"])
        prompt = (
            f"Skill: {case['skill']}\nObjective: {case['active_objective']}\n"
            f"Observation: {case['available_observations']}\nLearner: {case['learner_input']}"
        )
        try:
            parts = [
                part
                async for part in stream_sarvam_105b_sse(
                    get_settings(), build_persistent_tutor_system_prompt("English"), prompt
                )
            ]
            decision = parse_pedagogical_output("".join(parts), {})
            print(
                json.dumps(
                    {
                        "live_case": case["case_id"],
                        "action": decision.action,
                        "assessment": decision.assessment_status,
                        "action_matches": decision.action in case["expected"]["acceptable_actions"],
                        "assessment_matches": decision.assessment_status
                        in case["expected"]["acceptable_assessments"],
                    }
                )
            )
        except Exception as exc:
            print(json.dumps({"live_case": case["case_id"], "error": type(exc).__name__}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    asyncio.run(replay(parser.parse_args().live))
