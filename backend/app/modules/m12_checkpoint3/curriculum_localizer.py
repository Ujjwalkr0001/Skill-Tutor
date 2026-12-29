"""Single-call LLM localization for generated curriculum titles, objectives, and steps."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.app.core.config import AppSettings
from backend.app.modules.m07_5_demo.sarvam_adapters import generate_sarvam_reasoning_response
from backend.app.modules.m12_checkpoint3.language_config import (
    SUPPORTED_LANGUAGES,
    resolve_language_config,
)


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Parse a JSON object from raw LLM output, tolerating markdown code fences."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except ValueError:
            return None


async def localize_curriculum_plan(
    plan: Any,
    preferred_language: str,
    settings: AppSettings,
) -> Any:
    """
    Input:
        plan (PersonalizedCurriculumPlan):
            Generated curriculum plan whose default titles/objectives are English.
        preferred_language (str):
            Target learner teaching language code (e.g. `gu-IN`, `hi-IN`, `ta-IN`).
        settings (AppSettings):
            Application settings supplying Sarvam credentials and model name.

    Processing:
        1. Return `plan` untouched when target language is English (`en-IN`) or API key missing.
        2. Build one compact JSON payload containing module titles/objectives, lesson
           titles/objectives, and practical step instructions keyed by ID.
        3. Call `generate_sarvam_reasoning_response()` once to translate values naturally
           into the target language and script while preserving app/product names.
        4. Apply translated fields back onto a copy of `plan`, preserving all IDs/structure.

    Output:
        PersonalizedCurriculumPlan:
            Localized plan, or original `plan` if translation fails gracefully.

    Edge Cases Considered:
        - Zero hardcoded translated phrases.
        - Tolerates markdown-fenced or partial LLM JSON without dropping fields.
    """
    lang_cfg = resolve_language_config(preferred_language)
    if lang_cfg.teaching_language == "en-IN":
        return plan
    if settings.sarvam_api_key is None or not settings.sarvam_api_key.get_secret_value().strip():
        return plan

    modules_in: dict[str, dict[str, str]] = {}
    lessons_in: dict[str, dict[str, str]] = {}
    steps_in: dict[str, str] = {}
    for mod in getattr(plan, "modules", []) or []:
        modules_in[mod.module_id] = {
            "title": str(mod.title or ""),
            "objective": str(mod.objective or ""),
        }
        for les in getattr(mod, "lessons", []) or []:
            lessons_in[les.lesson_id] = {
                "title": str(les.title or ""),
                "learning_objective": str(les.learning_objective or ""),
            }
            for task in getattr(les, "practical_tasks", []) or []:
                for st in getattr(task, "steps", []) or []:
                    steps_in[st.step_id] = str(st.instruction or "")

    if not modules_in and not lessons_in:
        return plan

    lang_name = SUPPORTED_LANGUAGES.get(lang_cfg.teaching_language, {}).get(
        "name", lang_cfg.teaching_language
    )
    source_payload = {"modules": modules_in, "lessons": lessons_in, "steps": steps_in}
    system_prompt = (
        f"You are a curriculum translator. Translate every string value in the JSON into "
        f"natural, learner-friendly {lang_name} using {lang_cfg.preferred_script} script. "
        f"Keep all JSON keys/IDs unchanged. Keep software, app, product, and on-screen "
        f"button or label names readable as they appear in the interface. Return ONLY valid JSON."
    )
    try:
        raw, _latency = await generate_sarvam_reasoning_response(
            settings=settings,
            system_prompt=system_prompt,
            user_prompt=json.dumps(source_payload, ensure_ascii=False),
            max_tokens=900,
            timeout_seconds=12.0,
        )
    except Exception:
        return plan

    translated = _extract_json_object(raw)
    if not translated:
        return plan

    t_mods = translated.get("modules") if isinstance(translated.get("modules"), dict) else {}
    t_les = translated.get("lessons") if isinstance(translated.get("lessons"), dict) else {}
    t_steps = translated.get("steps") if isinstance(translated.get("steps"), dict) else {}

    updated_modules = []
    for mod in plan.modules:
        tm = t_mods.get(mod.module_id) if isinstance(t_mods.get(mod.module_id), dict) else {}
        updated_lessons = []
        for les in mod.lessons:
            tl = t_les.get(les.lesson_id) if isinstance(t_les.get(les.lesson_id), dict) else {}
            updated_tasks = []
            for task in les.practical_tasks:
                updated_steps = [
                    st.model_copy(update={"instruction": str(t_steps[st.step_id]).strip()})
                    if isinstance(t_steps.get(st.step_id), str) and t_steps[st.step_id].strip()
                    else st
                    for st in task.steps
                ]
                updated_tasks.append(task.model_copy(update={"steps": updated_steps}))
            updated_lessons.append(
                les.model_copy(
                    update={
                        "title": str(tl.get("title") or les.title).strip(),
                        "learning_objective": str(
                            tl.get("learning_objective") or les.learning_objective
                        ).strip(),
                        "practical_tasks": updated_tasks,
                    }
                )
            )
        updated_modules.append(
            mod.model_copy(
                update={
                    "title": str(tm.get("title") or mod.title).strip(),
                    "objective": str(tm.get("objective") or mod.objective).strip(),
                    "lessons": updated_lessons,
                }
            )
        )
    return plan.model_copy(update={"modules": updated_modules})


async def localize_session_text(
    sess: Any,
    preferred_language: str,
    settings: AppSettings,
) -> Any:
    """
    Input:
        sess (TeachingSession): Active teaching session whose compiled lesson text
            needs to match the newly selected teaching language.
        preferred_language (str): Target teaching language code (e.g. `hi-IN`, `gu-IN`, `en-IN`).
        settings (AppSettings): Application settings supplying Sarvam credentials.

    Processing:
        1. Resolve target language configuration and return early if API key is missing.
        2. Collect module title, lesson title, expected outcome, current tutor/learner
           instructions, and each step's objective/instruction into one JSON payload.
        3. Call `generate_sarvam_reasoning_response()` once at temperature 0.0 to
           translate values into the target language and script while keeping IDs and
           product/on-screen names readable.
        4. Apply non-empty translated fields back onto `sess.compiled_lesson_context`
           and `sess`, preserving progress and IDs.

    Output:
        TeachingSession: The mutated session with localized text (or unchanged on failure).
    """
    lang_cfg = resolve_language_config(preferred_language)
    if settings.sarvam_api_key is None or not settings.sarvam_api_key.get_secret_value().strip():
        return sess

    ctx = getattr(sess, "compiled_lesson_context", None)
    if ctx is None:
        return sess

    steps_in: dict[str, dict[str, str]] = {}
    for st in getattr(ctx, "ordered_teaching_steps", []) or []:
        steps_in[st.step_id] = {
            "objective": str(st.objective or ""),
            "instruction": str(st.instruction or ""),
        }

    source_payload = {
        "module_title": str(getattr(ctx, "module_title", "") or ""),
        "lesson_title": str(getattr(ctx, "lesson_title", "") or ""),
        "expected_final_outcome": str(getattr(ctx, "expected_final_outcome", "") or ""),
        "tutor_instruction": str(getattr(sess, "tutor_instruction", "") or ""),
        "learner_speech": str(getattr(sess, "learner_speech", "") or ""),
        "last_instruction": str(getattr(sess, "last_instruction", "") or ""),
        "steps": steps_in,
    }

    lang_name = SUPPORTED_LANGUAGES.get(lang_cfg.teaching_language, {}).get(
        "name", lang_cfg.teaching_language
    )
    system_prompt = (
        f"You are a lesson translator. Translate every string value in the JSON into "
        f"natural, learner-friendly {lang_name} using {lang_cfg.preferred_script} script. "
        f"Keep all JSON keys/IDs unchanged. Keep software, app, product, and on-screen "
        f"button or label names readable as they appear in the interface. Return ONLY valid JSON."
    )
    try:
        raw, _latency = await generate_sarvam_reasoning_response(
            settings=settings,
            system_prompt=system_prompt,
            user_prompt=json.dumps(source_payload, ensure_ascii=False),
            max_tokens=1200,
            timeout_seconds=12.0,
            temperature=0.0,
        )
    except Exception:
        return sess

    translated = _extract_json_object(raw)
    if not translated:
        return sess

    def _pick(key: str, current: str) -> str:
        val = translated.get(key)
        return val.strip() if isinstance(val, str) and val.strip() else current

    ctx.module_title = _pick("module_title", ctx.module_title)
    ctx.lesson_title = _pick("lesson_title", ctx.lesson_title)
    ctx.expected_final_outcome = _pick("expected_final_outcome", ctx.expected_final_outcome)
    sess.tutor_instruction = _pick("tutor_instruction", sess.tutor_instruction)
    sess.learner_speech = _pick("learner_speech", sess.learner_speech)
    sess.last_instruction = _pick("last_instruction", sess.last_instruction)

    t_steps = translated.get("steps") if isinstance(translated.get("steps"), dict) else {}
    for st in getattr(ctx, "ordered_teaching_steps", []) or []:
        ts = t_steps.get(st.step_id)
        if not isinstance(ts, dict):
            continue
        if isinstance(ts.get("objective"), str) and ts["objective"].strip():
            st.objective = ts["objective"].strip()
        if isinstance(ts.get("instruction"), str) and ts["instruction"].strip():
            st.instruction = ts["instruction"].strip()

    return sess
