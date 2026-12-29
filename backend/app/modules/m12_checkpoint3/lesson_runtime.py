"""Compiled lesson context, dynamic teaching steps, and shared TeachingSessionManager."""

from __future__ import annotations

import json
import os
import re
import secrets
import time
import unicodedata
import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m11_curriculum_planning.schemas import (
    CurriculumModuleSpec,
    LessonSpec,
    PersonalizedCurriculumPlan,
)
from backend.app.modules.m12_checkpoint3.language_config import (
    LanguageConfig,
    build_language_prompt_instruction,
    resolve_language_config,
)
from backend.app.modules.m12_checkpoint3.pedagogy import (
    CompetencyAssessment,
    LearnerIntent,
    PedagogicalAction,
    PedagogicalDecision,
    UnderstandingStatus,
)
from backend.app.modules.m12_checkpoint3.session_memory import (
    ConceptEvidenceRecord,
    ConceptMemoryState,
    ConversationEvent,
    MemoryDeliveryStatus,
    PendingQuestionRecord,
    PendingQuestionStatus,
    assemble_memory_context,
)
from backend.app.modules.m12_checkpoint3.teaching_plan import (
    ActivityStatus,
    PersistentTeachingPlan,
    build_initial_teaching_plan,
    render_active_plan_window,
    resume_suspended_activity,
    suspend_active_for_branch,
    update_plan_from_turn,
)


class TeachingState(StrEnum):
    """Canonical runtime waiting and teaching states owned by TeachingSessionManager."""

    INITIALIZING = "INITIALIZING"
    TEACHING = "TEACHING"
    EXPLAINING = "EXPLAINING"
    WAITING_FOR_LEARNER_RESPONSE = "WAITING_FOR_LEARNER_RESPONSE"
    WAITING_FOR_LEARNER_ACTION = "WAITING_FOR_LEARNER_ACTION"
    WAITING_FOR_ACTION = "WAITING_FOR_ACTION"
    LISTENING = "LISTENING"
    OBSERVING = "OBSERVING"
    EVALUATING = "EVALUATING"
    CORRECTING = "CORRECTING"
    REEXPLAINING = "REEXPLAINING"
    WAITING_FOR_RETRY = "WAITING_FOR_RETRY"
    READY_TO_PROGRESS = "READY_TO_PROGRESS"
    STEP_COMPLETED = "STEP_COMPLETED"
    LESSON_COMPLETED = "LESSON_COMPLETED"
    PAUSED = "PAUSED"
    STOPPED = "STOPPED"
    BLOCKED = "BLOCKED"


class ConnectionStage(StrEnum):
    """Explicit companion handshake stages distinguishing launch from active teaching."""

    PROCESS_LAUNCHED = "PROCESS_LAUNCHED"
    COMPANION_CONNECTED = "COMPANION_CONNECTED"
    SESSION_BOUND = "SESSION_BOUND"
    LESSON_CONTEXT_LOADED = "LESSON_CONTEXT_LOADED"
    TEACHING_STARTED = "TEACHING_STARTED"


class CompiledTeachingStep(BaseModel):
    """Executable, skill-agnostic step generated from lesson evidence."""

    step_id: str
    step_index: int
    objective: str
    instruction: str
    required_action: str
    visible_target_description: str = ""
    reference_evidence: list[str] = Field(default_factory=list)
    expected_pre_state: str
    expected_post_state: str
    observable_completion_conditions: list[str] = Field(default_factory=list)
    perception_capabilities: list[str] = Field(default_factory=list)
    verification_strategy: str
    corrective_guidance: str
    next_step_id: str | None = None


class CompiledLessonContext(BaseModel):
    """Compact compiled lesson payload shared across screen, camera, and audio tutors."""

    learner_id: str
    curriculum_id: str
    curriculum_version: int
    module_id: str
    module_index: int
    module_title: str
    lesson_id: str
    lesson_index: int
    lesson_title: str
    target_skill: str
    learning_objectives: list[str] = Field(default_factory=list)
    practical_task_id: str
    current_step_id: str
    ordered_teaching_steps: list[CompiledTeachingStep] = Field(default_factory=list)
    preferred_teaching_language: str
    language_config: LanguageConfig = Field(
        default_factory=lambda: resolve_language_config("en-IN")
    )
    learner_proficiency: str
    source_knowledge_unit_ids: list[str] = Field(default_factory=list)
    source_graph_node_ids: list[str] = Field(default_factory=list)
    reference_artifact_ids: list[str] = Field(default_factory=list)
    relevant_educational_context: str = ""
    expected_intermediate_states: list[str] = Field(default_factory=list)
    expected_final_outcome: str = ""
    required_observable_features: list[str] = Field(default_factory=list)
    critical_success_criteria: list[str] = Field(default_factory=list)
    selected_perception_plan: list[str] = Field(default_factory=list)
    selected_verification_plan: str = "GUIDED_OBSERVATION"
    selected_teaching_mode: str = "SCREEN_INTERACTIVE"
    common_mistakes: list[str] = Field(default_factory=list)
    corrective_feedback_strategy: str = "concise_grounded_retry"
    verification_limitations: list[str] = Field(default_factory=list)
    # Four independent readiness gates (never inferred from process launch or counts alone)
    curriculum_readiness: str = "PARTIALLY_VERIFIABLE"
    lesson_context_readiness: str = "READY"
    tutor_activation_readiness: str = "PENDING"
    verification_readiness: str = "GUIDANCE_ONLY"


class TeachingSession(BaseModel):
    """Authoritative teaching session shared by frontend, backend, Electron, and camera."""

    session_id: str
    binding_token: str
    binding_expires_at: float
    learner_id: str
    curriculum_id: str
    curriculum_version: int
    selected_module_id: str
    selected_lesson_id: str
    current_practical_task_id: str
    current_step_id: str
    compiled_lesson_context: CompiledLessonContext
    completed_steps: list[str] = Field(default_factory=list)
    current_observed_state: dict[str, Any] = Field(default_factory=dict)
    latest_verification_result: dict[str, Any] = Field(default_factory=dict)
    current_teaching_state: TeachingState = TeachingState.INITIALIZING
    connection_stage: ConnectionStage = ConnectionStage.SESSION_BOUND
    context_acknowledged: bool = False
    companion_connected_at: float | None = None
    tutor_instruction: str = ""
    learner_speech: str = ""
    last_instruction: str = ""
    retry_count: int = 0
    learner_questions: list[str] = Field(default_factory=list)
    conversation_history: list[dict[str, str]] = Field(default_factory=list)
    recent_observed_actions: list[str] = Field(default_factory=list)
    conversation_events: list[ConversationEvent] = Field(default_factory=list)
    pending_questions: list[PendingQuestionRecord] = Field(default_factory=list)
    concept_memory: dict[str, ConceptEvidenceRecord] = Field(default_factory=dict)
    seen_event_ids: list[str] = Field(default_factory=list)
    competency_assessments: dict[str, CompetencyAssessment] = Field(default_factory=dict)
    state_version: int = 1
    accepted_turns: dict[str, int] = Field(default_factory=dict)
    last_applied_turn: int = 0
    last_turn_seq: int = 0
    last_pedagogical_action: str = PedagogicalAction.INTRODUCE_TOPIC.value
    last_learner_intent: str = LearnerIntent.UNKNOWN.value
    last_decision_rationale: str = ""
    suspended_objective_id: str | None = None
    teaching_plan: PersistentTeachingPlan | None = None
    session_status: str = "ACTIVE"


def detect_stale_instruction_conflict(
    instruction_text: str,
    visible_labels: list[str] | None,
) -> list[str]:
    """
    Input:
        instruction_text (str): Cached curriculum instruction or prior explanation text.
        visible_labels (list[str] | None): Current live screen/camera OCR labels.

    Processing:
        1. Extract mid-sentence capitalized English UI-label candidates (len >= 4).
        2. Ignore common non-UI words and compare case-insensitively against live labels.

    Output:
        list[str]: Capitalized terms absent from live visible labels (empty if consistent).

    Edge Cases Considered:
        - Skill-agnostic: zero hardcoded app or tab names.
        - Returns `[]` safely when `visible_labels` is empty or unavailable.
    """
    if not instruction_text or not visible_labels:
        return []
    vis_norm = {" ".join(v.lower().split()) for v in visible_labels if v and v.strip()}
    if not vis_norm:
        return []
    ignore = {
        "ribbon",
        "window",
        "screen",
        "menu",
        "toolbar",
        "panel",
        "button",
        "click",
        "open",
        "select",
        "next",
        "step",
        "look",
        "check",
        "excel",
        "powerpoint",
        "word",
        "code",
        "sheet",
        "file",
        "page",
        "table",
        "chart",
        "form",
        "text",
        "note",
        "help",
        "task",
        "lesson",
        "module",
        "start",
    }
    conflicts: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(r"(?<!^)(?<!\.\s)\b([A-Z][a-z]{3,18})\b", instruction_text):
        word = match.group(1)
        low = word.lower()
        if low in ignore or low in seen:
            continue
        seen.add(low)
        if not any(low == v or low in v.split() for v in vis_norm):
            conflicts.append(word)
    return conflicts[:4]


def _extract_json_list(raw_text: str) -> list[dict[str, Any]] | None:
    """
    Input:
        raw_text (str): Raw LLM response expected to contain a JSON array of steps.

    Processing:
        1. Strip optional markdown fences and decode JSON array defensively.

    Output:
        list[dict[str, Any]] | None: Parsed list of step dictionaries or None.

    Edge Cases Considered:
        - Never raises on malformed or truncated LLM output.
    """
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", cleaned, flags=re.DOTALL)
    candidate = fence.group(1) if fence else cleaned
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        s_i = candidate.find("[")
        e_i = candidate.rfind("]")
        if s_i == -1 or e_i <= s_i:
            return None
        try:
            parsed = json.loads(candidate[s_i : e_i + 1])
        except json.JSONDecodeError:
            return None
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    return None


_RETRY_SPEECH_BY_LANGUAGE = {
    "hi-IN": "स्क्रीन पर दिया गया कदम फिर से करें और बताएं कि अब क्या दिखाई दे रहा है।",
    "gu-IN": "સ્ક્રીન પર આપેલું પગલું ફરી કરો અને હવે શું દેખાય છે તે જણાવો.",
    "mr-IN": "स्क्रीनवर दिलेली पायरी पुन्हा करा आणि आता काय दिसत आहे ते सांगा.",
    "bn-IN": "স্ক্রিনে দেওয়া ধাপটি আবার করুন এবং এখন কী দেখা যাচ্ছে তা বলুন।",
    "ta-IN": "திரையில் கொடுக்கப்பட்ட படியை மீண்டும் செய்து, இப்போது என்ன தெரிகிறது என்று சொல்லுங்கள்.",
    "te-IN": "స్క్రీన్‌పై ఇచ్చిన దశను మళ్లీ చేసి, ఇప్పుడు ఏమి కనిపిస్తుందో చెప్పండి.",
    "kn-IN": "ಪರದೆಯಲ್ಲಿರುವ ಹಂತವನ್ನು ಮತ್ತೆ ಮಾಡಿ, ಈಗ ಏನು ಕಾಣುತ್ತಿದೆ ಎಂದು ಹೇಳಿ.",
    "ml-IN": "സ്ക്രീനിലെ ഘട്ടം വീണ്ടും ചെയ്ത് ഇപ്പോൾ എന്താണ് കാണുന്നതെന്ന് പറയൂ.",
    "pa-IN": "ਸਕਰੀਨ ਉੱਤੇ ਦਿੱਤਾ ਕਦਮ ਦੁਬਾਰਾ ਕਰੋ ਅਤੇ ਦੱਸੋ ਕਿ ਹੁਣ ਕੀ ਦਿਖ ਰਿਹਾ ਹੈ।",
    "od-IN": "ସ୍କ୍ରିନ୍‌ରେ ଦିଆଯାଇଥିବା ପଦକ୍ଷେପଟି ପୁଣି କରନ୍ତୁ ଏବଂ ବର୍ତ୍ତମାନ କଣ ଦେଖାଯାଉଛି କୁହନ୍ତୁ।",
}


def _learner_retry_speech(language: str) -> str:
    """Return a learner-facing retry sentence, never an internal verification instruction."""
    code = resolve_language_config(language).teaching_language
    return _RETRY_SPEECH_BY_LANGUAGE.get(
        code,
        "Please try the visible step on screen again and tell me what you see.",
    )



async def generate_teaching_steps_llm(
    target_skill: str,
    lesson: LessonSpec,
    educational_context: str,
    teaching_mode: str,
    language: str,
    proficiency: str,
    current_screen_context: str = "",
) -> tuple[list[CompiledTeachingStep], list[str]]:
    """
    Input:
        target_skill (str): Skill name from curriculum plan.
        lesson (LessonSpec): Selected lesson metadata and objectives.
        educational_context (str): Compact excerpt from acquired educational evidence.
        teaching_mode (str): Selected delivery modality.
        language (str): Learner preferred teaching language (`hi`, `en`, etc.).
        proficiency (str): Learner proficiency level.
        current_screen_context (str): Optional current screen description supplied at session start.

    Processing:
        1. Call existing Sarvam text LLM to synthesize concrete, ordered, actionable
           teaching steps strictly grounded in the lesson objective and acquired evidence.
        2. Validate JSON into `CompiledTeachingStep` objects and link `next_step_id`.
        3. Surface generation failures to the learner instead of inventing generic steps.

    Output:
        tuple[list[CompiledTeachingStep], list[str]]: `(steps, limitations)`.

    Edge Cases Considered:
        - Skill-agnostic: never uses hardcoded PowerPoint, Excel, or handwriting steps.
        - Zero additional background Gemma calls (uses Sarvam text LLM once at session start).
    """
    limitations: list[str] = []
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise ValueError("Lesson generation is unavailable: model credentials are missing.")

    lang_cfg = resolve_language_config(language)
    lang_label = build_language_prompt_instruction(lang_cfg)
    sys_prompt = (
        "Generate 2 to 3 concise, ordered learning objectives / practical steps SPECIFIC to "
        "this exact lesson_title as a STRICT JSON array (no markdown, no extra text). "
        "Choose the number of steps naturally based on objective complexity — do NOT force "
        "a fixed count. These are adaptive teaching guidelines, NOT a rigid script. "
        "IMPORTANT: For STEP 1's 'instruction', write a warm, brief 1-sentence tutor welcome "
        "introducing yourself as the learner's HunarVerse AI tutor, naming the skill and "
        "lesson we are about to learn, and gently starting the lesson — do NOT jump straight "
        "to clicking a ribbon tab or button before greeting. "
        "Do not add a generic workspace setup step unless the selected lesson requires it. "
        "Every step must have a concrete, observable completion condition that can be "
        "checked from the learner's answer or the current screen. "
        "Each item MUST contain: objective (str), instruction (1 short spoken sentence), "
        "visible_target_description (str describing the visible target by meaning and region), "
        "required_action (str), expected_pre_state (str), expected_post_state (str), "
        "observable_completion_conditions (list[str]), corrective_guidance (str). "
        f"{lang_label}"
    )
    user_prompt = json.dumps(
        {
            "target_skill": target_skill,
            "lesson_title": lesson.title,
            "learning_objective": lesson.learning_objective,
            "proficiency": proficiency,
            "teaching_mode": teaching_mode,
            "instruction_language": lang_label,
            "educational_context": educational_context[:900],
            "current_screen_context": current_screen_context[:1600],
        },
        ensure_ascii=False,
    )
    perc = (
        ["gemma4_screen", "winocr", "box_snapper"]
        if teaching_mode == "SCREEN_INTERACTIVE"
        else (
            ["camera_opencv", "contour_analysis", "gemma4_on_demand"]
            if teaching_mode == "CAMERA_INTERACTIVE"
            else ["saaras_stt", "sarvam_llm", "bulbul_tts"]
        )
    )
    verif = (
        "OCR_AND_VISION_CHECK"
        if teaching_mode == "SCREEN_INTERACTIVE"
        else ("AMVE_CAMERA_CHECK" if teaching_mode == "CAMERA_INTERACTIVE" else "GUIDED_DIALOGUE")
    )

    try:
        import httpx

        base_url = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai/v1").rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"
        model = os.getenv("SARVAM_TEXT_MODEL", "sarvam-105b-conversations")
        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers={
                    "api-subscription-key": api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 2400,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        raw = str((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        items = _extract_json_list(raw)
        if not items:
            print(f"[STEP GEN] Invalid JSON from LLM (len={len(raw)}): {raw[:240]}", flush=True)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        raise ValueError(f"Lesson generation failed ({type(exc).__name__}).") from exc

    if not items:
        raise ValueError("Lesson generation returned incomplete JSON. Please try again.")

    def items_to_steps(raw_items: list[dict[str, Any]]) -> list[CompiledTeachingStep]:
        steps: list[CompiledTeachingStep] = []
        prefix = f"{lesson.lesson_id}_s"
        for idx, it in enumerate(raw_items[:5]):
            sid = f"{prefix}{len(steps) + 1}"
            obj_val = str(it.get("objective") or "").strip()
            inst_val = str(it.get("instruction") or "").strip()
            act_val = str(it.get("required_action") or "").strip()
            if not obj_val or not inst_val or not act_val:
                continue
            conds = [
                str(x).strip()
                for x in (it.get("observable_completion_conditions") or [])
                if str(x).strip()
            ]
            post = str(it.get("expected_post_state") or obj_val).strip()
            pre = str(it.get("expected_pre_state") or "Before performing this step.").strip()
            vis = str(it.get("visible_target_description") or act_val).strip()
            if not conds:
                if post:
                    conds = [post]
                else:
                    continue
            steps.append(
                CompiledTeachingStep(
                    step_id=sid,
                    step_index=len(steps) + 1,
                    objective=obj_val,
                    instruction=inst_val,
                    required_action=act_val,
                    visible_target_description=vis,
                    reference_evidence=lesson.source_candidate_ids[:2],
                    expected_pre_state=pre,
                    expected_post_state=post,
                    observable_completion_conditions=conds,
                    perception_capabilities=perc,
                    verification_strategy=verif,
                    corrective_guidance=str(
                        it.get("corrective_guidance") or _learner_retry_speech(language)
                    ).strip(),
                    next_step_id=None,
                )
            )
        if not steps:
            raise ValueError("Generated lesson has no checkable steps.")
        for idx in range(len(steps) - 1):
            steps[idx].next_step_id = steps[idx + 1].step_id
        return steps

    steps = items_to_steps(items)
    invalid = _steps_outside_lesson_competency(steps, target_skill, lesson, educational_context)
    if invalid:
        limitations.append(
            f"Checking {len(invalid)} step(s) without exact word overlap with the selected lesson."
        )
        repair_prompt = (
            f"{user_prompt}\n\nThe previous step indexes {invalid} had no exact word overlap "
            "with the selected lesson; translation or paraphrase may be the reason. "
            "Regenerate the complete JSON array. Every objective, action, and expected result must "
            "teach only the selected lesson title and learning objective; do not introduce an unrelated skill."
        )
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                repair_resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "api-subscription-key": api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": sys_prompt},
                            {"role": "user", "content": repair_prompt},
                        ],
                        "temperature": 0.1,
                        "max_tokens": 2400,
                    },
                )
                repair_resp.raise_for_status()
            repaired_choices = repair_resp.json().get("choices") or []
            repaired_raw = str((repaired_choices[0].get("message") or {}).get("content") or "").strip() if repaired_choices else ""
            repaired_items = _extract_json_list(repaired_raw)
            if not repaired_items:
                raise ValueError("Regenerated lesson JSON is incomplete.")
            repaired_steps = items_to_steps(repaired_items)
            still_invalid = _steps_outside_lesson_competency(
                repaired_steps, target_skill, lesson, educational_context
            )
            if repaired_steps and not still_invalid:
                steps = repaired_steps
                print("[STEP GEN] competency validation passed after regeneration", flush=True)
            elif repaired_steps and len(still_invalid) < len(repaired_steps):
                # At least one regenerated step overlaps the lesson scope; concrete
                # follow-up UI actions often omit repeating the lesson title word-for-word.
                steps = repaired_steps
                limitations.append(
                    "Some follow-up steps omitted exact lesson-title words after regeneration; "
                    "retained because the lesson as a whole matches the selected competency."
                )
                print(
                    f"[STEP GEN] partial lexical overlap accepted after regeneration "
                    f"(unmatched={still_invalid}/{len(repaired_steps)})",
                    flush=True,
                )
            elif (
                repaired_steps
                and lang_cfg.teaching_language != "en-IN"
                and _has_non_latin_step_content(repaired_steps)
            ):
                # The curriculum often uses English titles while the requested
                # teaching language uses another script. A word-overlap check
                # cannot prove that the repaired steps are unrelated in this case.
                steps = repaired_steps
                limitations.append(
                    "Lesson scope could not be confirmed by word overlap across languages; "
                    "repaired steps retain their checkable completion criteria."
                )
                print(
                    "[STEP GEN] cross-language lexical check inconclusive after regeneration",
                    flush=True,
                )
            else:
                raise ValueError("Regenerated steps do not match the selected lesson.")
        except Exception as exc:
            import traceback
            traceback.print_exc()
            raise ValueError(f"Could not generate checkable steps ({type(exc).__name__}).") from exc

    return steps, limitations


def _has_non_latin_step_content(steps: list[CompiledTeachingStep]) -> bool:
    """Detect generated lesson fields that cannot be compared to English by word overlap."""
    content = " ".join(
        f"{step.objective} {step.required_action} "
        f"{step.visible_target_description} {step.expected_post_state}"
        for step in steps
    )
    return any(
        char.isalpha() and "LATIN" not in unicodedata.name(char, "")
        for char in content
    )


def _steps_outside_lesson_competency(
    steps: list[CompiledTeachingStep],
    target_skill: str,
    lesson: LessonSpec,
    educational_context: str,
) -> list[int]:
    """Return step indexes without exact word overlap, an inconclusive scope heuristic."""
    import re

    scope = " ".join(
        [target_skill, lesson.title, lesson.learning_objective, educational_context]
    ).casefold()
    scope_terms = {
        token for token in re.findall(r"[\w]+", scope, flags=re.UNICODE) if len(token) >= 4
    }
    if not scope_terms:
        return []
    invalid: list[int] = []
    for step in steps:
        text = " ".join(
            [
                step.objective,
                step.required_action,
                step.visible_target_description,
                step.expected_post_state,
            ]
        ).casefold()
        step_terms = {token for token in re.findall(r"[\w]+", text, flags=re.UNICODE) if len(token) >= 4}
        if not step_terms.intersection(scope_terms):
            invalid.append(step.step_index)
    return invalid


def _find_lesson(
    plan: PersonalizedCurriculumPlan, lesson_id: str
) -> tuple[int, CurriculumModuleSpec, int, LessonSpec]:
    """
    Input:
        plan (PersonalizedCurriculumPlan): Stored curriculum plan.
        lesson_id (str): Requested lesson identifier.

    Processing:
        1. Locate `(module_index, module, lesson_index, lesson)` matching `lesson_id`.

    Output:
        tuple[int, CurriculumModuleSpec, int, LessonSpec]: Matched lesson tuple.

    Edge Cases Considered:
        - Raises `KeyError` when `lesson_id` is absent from the curriculum plan.
    """
    for m_idx, mod in enumerate(plan.modules):
        for l_idx, les in enumerate(mod.lessons):
            if les.lesson_id == lesson_id:
                return m_idx + 1, mod, l_idx + 1, les
    raise KeyError(f"Lesson '{lesson_id}' not found in curriculum '{plan.curriculum_id}'.")


def _extract_educational_context(plan: PersonalizedCurriculumPlan, lesson: LessonSpec) -> str:
    """
    Input:
        plan (PersonalizedCurriculumPlan): Curriculum containing evaluations and evidence.
        lesson (LessonSpec): Selected lesson referencing source candidate IDs.

    Processing:
        1. Gather concise evidence descriptions matching the lesson's `source_candidate_ids`.

    Output:
        str: Compact educational context string (bounded under 1200 characters).

    Edge Cases Considered:
        - Falls back to the lesson's own learning objective when evidence snippets are empty.
    """
    snippets: list[str] = []
    src_set = set(lesson.source_candidate_ids)
    for ev in plan.evidence_items:
        if ev.candidate_id in src_set and ev.summary:
            snippets.append(ev.summary.strip())
    if not snippets:
        for res in plan.resource_evaluations:
            if res.candidate_id in src_set and res.title:
                snippets.append(f"Resource: {res.title}")
    combined = " | ".join(snippets) if snippets else lesson.learning_objective
    return combined[:1200]


async def compile_lesson_context(
    plan: PersonalizedCurriculumPlan,
    lesson_id: str,
    teaching_mode: str,
    preferred_language: str,
    proficiency: str,
    current_screen_context: str = "",
    graph_node_ids: list[str] | None = None,
) -> CompiledLessonContext:
    """
    Input:
        plan (PersonalizedCurriculumPlan): Persisted curriculum plan.
        lesson_id (str): Target lesson identifier to compile.
        teaching_mode (str): Active modality (`SCREEN_INTERACTIVE`, `CAMERA_INTERACTIVE`, etc.).
        preferred_language (str): Learner preferred language code.
        proficiency (str): Learner proficiency level.
        graph_node_ids (list[str] | None): Optional Neo4j node IDs linked to this curriculum.

    Processing:
        1. Locate target module & lesson inside `plan`.
        2. Gather compact acquired educational context + common mistakes from competencies.
        3. Generate ordered executable teaching steps via `generate_teaching_steps_llm()`.
        4. Compute 4 honest independent readiness flags.

    Output:
        CompiledLessonContext: Complete compact lesson runtime payload.

    Edge Cases Considered:
        - Never reports `VERIFICATION_READY` unless real evidence and steps exist.
    """
    m_idx, mod, l_idx, les = _find_lesson(plan, lesson_id)
    edu_ctx = _extract_educational_context(plan, les)
    steps, lims = await generate_teaching_steps_llm(
        target_skill=plan.target_skill,
        lesson=les,
        educational_context=edu_ctx,
        teaching_mode=teaching_mode,
        language=preferred_language,
        proficiency=proficiency,
        current_screen_context=current_screen_context,
    )
    comp_ids = set(les.target_competency_ids)
    mistakes: list[str] = []
    for comp in plan.competencies:
        if comp.competency_id in comp_ids:
            mistakes.extend(comp.common_mistakes)

    has_acquired = bool(plan.acquired_resource_ids)
    verif_ready = (
        "VERIFICATION_READY"
        if (
            has_acquired and steps and teaching_mode in {"SCREEN_INTERACTIVE", "CAMERA_INTERACTIVE"}
        )
        else ("PARTIALLY_VERIFIABLE" if steps else "GUIDANCE_ONLY")
    )
    if teaching_mode == "AUDIO_INTERACTIVE":
        verif_ready = "GUIDANCE_ONLY"

    perc_plan = (
        ["Gemma 4 Screen Understanding", "WinOCR", "box_snapper"]
        if teaching_mode == "SCREEN_INTERACTIVE"
        else (
            ["OpenCV AMVE Verification", "Gemma 4 On-Demand", "SVG Overlay"]
            if teaching_mode == "CAMERA_INTERACTIVE"
            else ["Saaras v4 STT", "Sarvam LLM", "Bulbul v4 WS"]
        )
    )
    verif_plan = (
        "OCR_AND_VISION_STATE_CHECK"
        if teaching_mode == "SCREEN_INTERACTIVE"
        else (
            "AMVE_PHYSICAL_VERIFICATION" if teaching_mode == "CAMERA_INTERACTIVE" else "GUIDED_ONLY"
        )
    )

    lang_cfg = resolve_language_config(preferred_language)
    return CompiledLessonContext(
        learner_id=plan.learner_id,
        curriculum_id=plan.curriculum_id,
        curriculum_version=plan.curriculum_version,
        module_id=mod.module_id,
        module_index=m_idx,
        module_title=mod.title,
        lesson_id=les.lesson_id,
        lesson_index=l_idx,
        lesson_title=les.title,
        target_skill=plan.target_skill,
        learning_objectives=[les.learning_objective],
        practical_task_id=f"task_{les.lesson_id}",
        current_step_id=steps[0].step_id,
        ordered_teaching_steps=steps,
        preferred_teaching_language=lang_cfg.teaching_language,
        language_config=lang_cfg,
        learner_proficiency=proficiency,
        source_knowledge_unit_ids=plan.knowledge_unit_ids[:8],
        source_graph_node_ids=(graph_node_ids or [])[:8],
        reference_artifact_ids=plan.ingested_artifact_ids[:6],
        relevant_educational_context=edu_ctx,
        expected_intermediate_states=[s.expected_post_state for s in steps[:-1]],
        expected_final_outcome=steps[-1].expected_post_state,
        required_observable_features=[c for s in steps for c in s.observable_completion_conditions][
            :6
        ],
        critical_success_criteria=[steps[-1].expected_post_state],
        selected_perception_plan=perc_plan,
        selected_verification_plan=verif_plan,
        selected_teaching_mode=teaching_mode,
        common_mistakes=list(dict.fromkeys(mistakes))[:5],
        corrective_feedback_strategy="concise_grounded_retry",
        verification_limitations=lims
        + ([] if has_acquired else ["No acquired content available."]),
        curriculum_readiness=plan.teaching_readiness_status,
        lesson_context_readiness="READY" if steps else "BLOCKED",
        tutor_activation_readiness="READY",
        verification_readiness=verif_ready,
    )


class TeachingSessionManager:
    """In-memory single source of truth for active teaching sessions across all modalities."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize isolated session map and curriculum cache.

        Output:
            None.

        Edge Cases Considered:
            - Learner isolation enforced on every lookup via `learner_id` check.
        """
        self._sessions: dict[str, TeachingSession] = {}
        self._curricula: dict[str, PersonalizedCurriculumPlan] = {}
        self._graph_nodes_by_curriculum: dict[str, list[str]] = {}
        self._latest_session_id: str | None = None

    def store_curriculum(
        self, plan: PersonalizedCurriculumPlan, graph_node_ids: list[str] | None = None
    ) -> None:
        """
        Input:
            plan (PersonalizedCurriculumPlan): Freshly prepared curriculum plan.
            graph_node_ids (list[str] | None): Associated Neo4j node IDs.

        Processing:
            1. Cache plan and node IDs keyed by `curriculum_id`.

        Output:
            None.

        Edge Cases Considered:
            - Allows starting any lesson immediately without re-running discovery.
        """
        self._curricula[plan.curriculum_id] = plan
        self._graph_nodes_by_curriculum[plan.curriculum_id] = list(graph_node_ids or [])

    def get_curriculum(self, curriculum_id: str, learner_id: str) -> PersonalizedCurriculumPlan:
        """
        Input:
            curriculum_id (str): Curriculum identifier.
            learner_id (str): Requesting learner ID for ownership enforcement.

        Processing:
            1. Look up curriculum and verify ownership.

        Output:
            PersonalizedCurriculumPlan: Authorized curriculum plan.

        Edge Cases Considered:
            - Raises `KeyError` if missing, `PermissionError` if wrong learner.
        """
        plan = self._curricula.get(curriculum_id)
        if plan is None:
            raise KeyError(f"Curriculum '{curriculum_id}' not found.")
        if plan.learner_id != learner_id:
            raise PermissionError("Curriculum belongs to a different learner.")
        return plan

    def get_graph_nodes(self, curriculum_id: str) -> list[str]:
        """
        Input:
            curriculum_id (str): Curriculum identifier.

        Processing:
            1. Return cached Neo4j node IDs associated with this curriculum.

        Output:
            list[str]: List of graph node IDs.

        Edge Cases Considered:
            - Returns empty list cleanly when none were recorded.
        """
        return list(self._graph_nodes_by_curriculum.get(curriculum_id, []))

    def create_session(self, ctx: CompiledLessonContext) -> TeachingSession:
        """
        Input:
            ctx (CompiledLessonContext): Compiled lesson context for the selected lesson.

        Processing:
            1. Allocate opaque `session_id` and short-lived `binding_token` (15-min TTL).
            2. Create authoritative `TeachingSession` initialized at step 1.

        Output:
            TeachingSession: Newly created teaching session.

        Edge Cases Considered:
            - Never exposes credentials or raw learner data in session identifiers.
        """
        sid = f"ts_{uuid.uuid4().hex[:12]}"
        tok = secrets.token_urlsafe(18)
        first_step = ctx.ordered_teaching_steps[0]
        sess = TeachingSession(
            session_id=sid,
            binding_token=tok,
            binding_expires_at=time.time() + 900.0,
            learner_id=ctx.learner_id,
            curriculum_id=ctx.curriculum_id,
            curriculum_version=ctx.curriculum_version,
            selected_module_id=ctx.module_id,
            selected_lesson_id=ctx.lesson_id,
            current_practical_task_id=ctx.practical_task_id,
            current_step_id=first_step.step_id,
            compiled_lesson_context=ctx,
            current_teaching_state=TeachingState.INITIALIZING,
            connection_stage=ConnectionStage.SESSION_BOUND,
            tutor_instruction=first_step.instruction,
            learner_speech=first_step.instruction,
            last_instruction=first_step.instruction,
            teaching_plan=build_initial_teaching_plan(sid, ctx),
        )
        self._sessions[sid] = sess
        self._latest_session_id = sid
        return sess

    def get_session(self, session_id: str) -> TeachingSession | None:
        """
        Input:
            session_id (str): Teaching session identifier.

        Processing:
            1. Return matching session from authoritative store.

        Output:
            TeachingSession | None: Session if present, else None.

        Edge Cases Considered:
            - Safe for lookup on legacy demo session IDs (returns None cleanly).
        """
        return self._sessions.get(session_id)

    def get_latest_session(self) -> TeachingSession | None:
        """
        Input:
            None.

        Processing:
            1. Return the most recently created active session (used by local Electron auto-bind).

        Output:
            TeachingSession | None: Latest active session or None.

        Edge Cases Considered:
            - Returns None if no teaching session has been created yet.
        """
        if not self._latest_session_id:
            return None
        return self._sessions.get(self._latest_session_id)

    def bind_companion(self, session_id: str, binding_token: str | None = None) -> TeachingSession:
        """
        Input:
            session_id (str): Target teaching session ID.
            binding_token (str | None): Optional short-lived binding token for handshake check.

        Processing:
            1. Validate session existence and optional token expiry.
            2. Transition `connection_stage` to `COMPANION_CONNECTED` -> `SESSION_BOUND`.

        Output:
            TeachingSession: Updated bound session.

        Edge Cases Considered:
            - Rejects expired or mismatched binding tokens with `PermissionError`.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            raise KeyError(f"Teaching session '{session_id}' not found.")
        if binding_token is not None:
            if time.time() > sess.binding_expires_at:
                raise PermissionError("Session binding token expired.")
            if not secrets.compare_digest(binding_token, sess.binding_token):
                raise PermissionError("Invalid session binding token.")
        sess.companion_connected_at = time.time()
        if not sess.context_acknowledged:
            sess.connection_stage = ConnectionStage.SESSION_BOUND
        return sess

    def acknowledge_context(self, session_id: str) -> TeachingSession:
        """
        Input:
            session_id (str): Active teaching session ID.

        Processing:
            1. Mark `context_acknowledged = True`, advance stage to `TEACHING_STARTED`,
               and move teaching state to `EXPLAINING` -> `WAITING_FOR_ACTION`.

        Output:
            TeachingSession: Updated session ready for autonomous first instruction.

        Edge Cases Considered:
            - Idempotent if called again on reconnect.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            raise KeyError(f"Teaching session '{session_id}' not found.")
        sess.context_acknowledged = True
        sess.connection_stage = ConnectionStage.TEACHING_STARTED
        if sess.current_teaching_state == TeachingState.INITIALIZING:
            sess.current_teaching_state = TeachingState.WAITING_FOR_ACTION
        return sess

    def get_current_step(self, session_id: str) -> CompiledTeachingStep:
        """
        Input:
            session_id (str): Active teaching session ID.

        Processing:
            1. Return the `CompiledTeachingStep` matching `session.current_step_id`.

        Output:
            CompiledTeachingStep: Current executable step.

        Edge Cases Considered:
            - Falls back to first step if `current_step_id` ever desynchronizes.
        """
        sess = self._sessions[session_id]
        for s in sess.compiled_lesson_context.ordered_teaching_steps:
            if s.step_id == sess.current_step_id:
                return s
        return sess.compiled_lesson_context.ordered_teaching_steps[0]

    def advance_step(self, session_id: str) -> TeachingSession:
        """
        Input:
            session_id (str): Active teaching session ID.

        Processing:
            1. Mark current step completed.
            2. Advance to `next_step_id` or transition to `LESSON_COMPLETED`.

        Output:
            TeachingSession: Updated authoritative session state.

        Edge Cases Considered:
            - Safe to invoke on the final step (marks `LESSON_COMPLETED`).
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            raise KeyError(f"Teaching session '{session_id}' not found.")
        cur = self.get_current_step(session_id)
        if cur.step_id not in sess.completed_steps:
            sess.completed_steps.append(cur.step_id)
        sess.retry_count = 0
        if cur.next_step_id:
            sess.current_step_id = cur.next_step_id
            sess.compiled_lesson_context.current_step_id = cur.next_step_id
            nxt = self.get_current_step(session_id)
            sess.tutor_instruction = nxt.instruction
            sess.learner_speech = nxt.instruction
            sess.last_instruction = nxt.instruction
            sess.current_teaching_state = TeachingState.WAITING_FOR_ACTION
        else:
            sess.current_teaching_state = TeachingState.LESSON_COMPLETED
            sess.session_status = "COMPLETED"
            completion_speech = (
                "शाबाश! आपने यह पूरा लेसन पूरा कर लिया।"
                if sess.compiled_lesson_context.preferred_teaching_language.startswith("hi")
                else "Well done! You completed all steps in this lesson."
            )
            sess.tutor_instruction = "Lesson completed."
            sess.learner_speech = completion_speech
            sess.last_instruction = completion_speech
        return sess

    def record_correction(self, session_id: str, feedback: str) -> TeachingSession:
        """
        Input:
            session_id (str): Active teaching session ID.
            feedback (str): Grounded corrective feedback shown/spoken to learner.

        Processing:
            1. Increment retry counter and keep current step active in `WAITING_FOR_RETRY`.

        Output:
            TeachingSession: Updated session state.

        Edge Cases Considered:
            - Never advances the lesson step on an incorrect attempt.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            raise KeyError(f"Teaching session '{session_id}' not found.")
        sess.retry_count += 1
        sess.tutor_instruction = "Explain the current step again after the learner's unsuccessful attempt."
        cur = self.get_current_step(session_id)
        learner_feedback = (feedback or "").strip()
        if not learner_feedback or learner_feedback == cur.corrective_guidance:
            learner_feedback = _learner_retry_speech(
                sess.compiled_lesson_context.preferred_teaching_language
            )
        sess.learner_speech = learner_feedback
        sess.last_instruction = learner_feedback
        sess.current_teaching_state = TeachingState.WAITING_FOR_RETRY
        return sess

    def set_status(self, session_id: str, state: TeachingState, status: str) -> TeachingSession:
        """
        Input:
            session_id (str): Active teaching session ID.
            state (TeachingState): New teaching state.
            status (str): Session status label (`ACTIVE`, `PAUSED`, `STOPPED`).

        Processing:
            1. Update session state atomically.

        Output:
            TeachingSession: Updated session.

        Edge Cases Considered:
            - Raises `KeyError` if session ID does not exist.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            raise KeyError(f"Teaching session '{session_id}' not found.")
        sess.current_teaching_state = state
        sess.session_status = status
        return sess

    def switch_teaching_language(self, session_id: str, new_language: str) -> TeachingSession:
        """
        Input:
            session_id (str): Active teaching session ID.
            new_language (str): Target language code or name requested by learner.

        Processing:
            1. Validate and resolve the new `LanguageConfig`.
            2. Update session and compiled lesson language fields while preserving
               curriculum, lesson, completed steps, history, and observation state.

        Output:
            TeachingSession: Updated session with new active `LanguageConfig`.

        Edge Cases Considered:
            - Raises `KeyError` if session is missing.
            - Never resets lesson progress or drops conversation context.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            raise KeyError(f"Teaching session '{session_id}' not found.")
        old_cfg = sess.compiled_lesson_context.language_config
        if new_language.strip().lower() == "auto":
            old_cfg.language_locked = False
            sess.compiled_lesson_context.language_config = old_cfg
            return sess
        new_cfg = resolve_language_config(
            teaching_language=new_language,
            learner_input_language=old_cfg.learner_input_language,
            resource_languages=old_cfg.resource_languages,
            target_learning_language=old_cfg.target_learning_language,
            code_switching_policy=old_cfg.code_switching_policy,
        )
        new_cfg.language_locked = True
        sess.compiled_lesson_context.language_config = new_cfg
        sess.compiled_lesson_context.preferred_teaching_language = new_cfg.teaching_language
        return sess

    def record_conversation_turn(
        self,
        session_id: str,
        learner_text: str,
        tutor_reply: str,
        observed_summary: str | None = None,
        event_id: str | None = None,
        delivery_status: MemoryDeliveryStatus = MemoryDeliveryStatus.TRANSMITTED,
        turn_seq: int = 0,
        answers_pending: bool = True,
        resolved_answer: bool = False,
        question_text: str = "",
    ) -> None:
        """
        Input:
            session_id (str): Active teaching session ID.
            learner_text (str): Learner's spoken or typed utterance.
            tutor_reply (str): Tutor's grounded response.
            observed_summary (str | None): Optional compact screen/camera observation note.
            event_id (str | None): Optional idempotent event key preventing duplicate writes.
            delivery_status (MemoryDeliveryStatus): Delivery state of tutor response.
            turn_seq (int): Monotonic turn sequence number.

        Processing:
            1. Deduplicate via `seen_event_ids` when `event_id` is supplied.
            2. Append full untruncated `ConversationEvent` records to structured memory.
            3. Track unresolved `PendingQuestionRecord` entries independent of runtime state.
            4. Mark current objective concept as `EXPLAINED` (never `UNDERSTOOD`/`VERIFIED`).

        Output:
            None.

        Edge Cases Considered:
            - Safely no-ops if `session_id` is not an active teaching session.
            - Preserves backward-compatible `conversation_history` rolling buffer.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return
        clean_l = learner_text.strip()
        clean_t = tutor_reply.strip()
        base_id = event_id or f"{session_id}:t{turn_seq or (len(sess.conversation_events) + 1)}"
        if event_id and event_id in sess.seen_event_ids:
            return
        if event_id:
            sess.seen_event_ids.append(event_id)
            sess.seen_event_ids = sess.seen_event_ids[-120:]

        cur_step = self.get_current_step(session_id)
        ctx = sess.compiled_lesson_context
        seq = turn_seq or sess.last_turn_seq
        learner_recorded = turn_seq and any(
            ev.role == "learner" and ev.turn_seq == turn_seq for ev in sess.conversation_events
        )
        if clean_l and not learner_recorded:
            sess.learner_questions.append(clean_l)
            sess.learner_questions = sess.learner_questions[-12:]
            sess.conversation_events.append(
                ConversationEvent(
                    event_id=f"{base_id}:L",
                    session_id=session_id,
                    learner_id=sess.learner_id,
                    target_skill=ctx.target_skill,
                    turn_seq=seq,
                    role="learner",
                    text=clean_l,
                    delivery_status=MemoryDeliveryStatus.PLAYBACK_COMPLETED,
                    objective_id=cur_step.step_id,
                    observed_summary=observed_summary.strip() if observed_summary else None,
                )
            )
        if clean_l:
            # Attach learner answer to latest open pending question without wiping it
            for pq in reversed(sess.pending_questions) if answers_pending else ():
                if pq.status in {
                    PendingQuestionStatus.OPEN,
                    PendingQuestionStatus.PARTIALLY_ANSWERED,
                    PendingQuestionStatus.CLARIFIED,
                }:
                    pq.learner_answers.append(clean_l)
                    pq.learner_answers = pq.learner_answers[-4:]
                    if resolved_answer:
                        pq.status = PendingQuestionStatus.RESOLVED
                        pq.resolved_at = time.time()
                    elif pq.status == PendingQuestionStatus.OPEN:
                        pq.status = PendingQuestionStatus.PARTIALLY_ANSWERED
                    break
        if clean_t:
            sess.conversation_events.append(
                ConversationEvent(
                    event_id=f"{base_id}:T",
                    session_id=session_id,
                    learner_id=sess.learner_id,
                    target_skill=ctx.target_skill,
                    turn_seq=seq,
                    role="tutor",
                    text=clean_t,
                    delivery_status=delivery_status,
                    objective_id=cur_step.step_id,
                    observed_summary=observed_summary.strip() if observed_summary else None,
                )
            )
            if question_text or "?" in clean_t[-160:]:
                q_id = f"{base_id}:question"
                sess.pending_questions.append(
                    PendingQuestionRecord(
                        question_id=q_id,
                        objective_id=cur_step.step_id,
                        question_text=question_text or clean_t,
                        status=PendingQuestionStatus.OPEN,
                    )
                )
                sess.pending_questions = sess.pending_questions[-12:]
            c_key = cur_step.step_id
            if c_key not in sess.concept_memory:
                sess.concept_memory[c_key] = ConceptEvidenceRecord(
                    concept_key=c_key,
                    objective_id=cur_step.step_id,
                    state=ConceptMemoryState.EXPLAINED,
                )
        sess.conversation_events = sess.conversation_events[-60:]
        sess.conversation_history.append({"learner": clean_l, "tutor": clean_t})
        sess.conversation_history = sess.conversation_history[-8:]
        if observed_summary and observed_summary.strip():
            sess.recent_observed_actions.append(observed_summary.strip())
            sess.recent_observed_actions = sess.recent_observed_actions[-8:]

    def mark_delivery_status(
        self,
        session_id: str,
        status: MemoryDeliveryStatus,
        event_id: str | None = None,
    ) -> bool:
        """
        Input:
            session_id (str): Active teaching session ID.
            status (MemoryDeliveryStatus): Updated playback acknowledgement state.
            event_id (str | None): Optional specific tutor event ID; defaults to latest tutor event.

        Processing:
            1. Locate matching tutor `ConversationEvent` and update `delivery_status`.

        Output:
            bool: `True` if updated; `False` if session or matching tutor event was not found.

        Edge Cases Considered:
            - Safe no-op for freeform sessions not managed by `TeachingSessionManager`.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return False
        for ev in reversed(sess.conversation_events):
            if ev.role != "tutor":
                continue
            if event_id is None or ev.event_id == event_id:
                ev.delivery_status = status
                return True
        return False

    def restore_session_from_dict(self, data: dict[str, Any]) -> TeachingSession:
        """
        Input:
            data (dict[str, Any]): Serialized session snapshot loaded from durable storage.

        Processing:
            1. Validate into `TeachingSession` and register in active working memory.

        Output:
            TeachingSession: Restored authoritative teaching session.

        Edge Cases Considered:
            - Never overwrites a strictly newer in-memory `state_version`.
        """
        restored = TeachingSession.model_validate(data)
        if restored.teaching_plan is None:
            plan = build_initial_teaching_plan(
                restored.session_id, restored.compiled_lesson_context
            )
            for activity in plan.activities:
                if activity.step_id in restored.completed_steps:
                    activity.status = ActivityStatus.SKIPPED
            plan.active_activity_id = next(
                (
                    a.activity_id
                    for a in plan.activities
                    if a.step_id == restored.current_step_id and a.status == ActivityStatus.PLANNED
                ),
                None,
            )
            restored.teaching_plan = plan
        existing = self._sessions.get(restored.session_id)
        if existing is not None and existing.state_version > restored.state_version:
            return existing
        self._sessions[restored.session_id] = restored
        return restored

    def get_or_create_assessment(
        self, session_id: str, step: CompiledTeachingStep | None = None
    ) -> CompetencyAssessment:
        """
        Input:
            session_id (str): Active teaching session ID.
            step (CompiledTeachingStep | None): Objective step (defaults to current step).

        Processing:
            1. Retrieve or initialize the `CompetencyAssessment` record for this objective.

        Output:
            CompetencyAssessment: Authoritative assessment state for the objective.

        Edge Cases Considered:
            - Never fabricates mastery scores; initializes honestly at `NOT_ASSESSED`.
        """
        sess = self._sessions[session_id]
        target = step or self.get_current_step(session_id)
        existing = sess.competency_assessments.get(target.step_id)
        if existing is None:
            existing = CompetencyAssessment(
                objective_id=target.step_id,
                objective_title=target.objective,
            )
            sess.competency_assessments[target.step_id] = existing
        return existing

    def allocate_turn_seq(
        self, session_id: str, client_turn_id: str = "", transcript: str = ""
    ) -> int:
        """
        Input:
            session_id (str): Active teaching session ID.

        Processing:
            1. Monotonically increment `last_turn_seq` so older async turns can be rejected.

        Output:
            int: Allocated turn sequence identifier.

        Edge Cases Considered:
            - Returns 0 if `session_id` is not an active CP3 teaching session.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return 0
        if client_turn_id and client_turn_id in sess.accepted_turns:
            return sess.accepted_turns[client_turn_id]
        sess.last_turn_seq += 1
        if client_turn_id:
            sess.accepted_turns[client_turn_id] = sess.last_turn_seq
            if len(sess.accepted_turns) > 120:
                del sess.accepted_turns[next(iter(sess.accepted_turns))]
        if transcript:
            self.record_conversation_turn(
                session_id, transcript, "", turn_seq=sess.last_turn_seq, answers_pending=False
            )
        return sess.last_turn_seq

    def apply_pedagogical_decision(
        self,
        session_id: str,
        decision: PedagogicalDecision,
        learner_text: str,
        observed_summary: str | None = None,
        turn_seq: int | None = None,
        screen_evidence_current: bool = False,
    ) -> tuple[TeachingSession | None, bool]:
        """
        Input:
            session_id (str): Active teaching session ID.
            decision (PedagogicalDecision): Validated decision parsed from the LLM turn.
            learner_text (str): Learner utterance that triggered this turn.
            observed_summary (str | None): Optional observation evidence summary.
            turn_seq (int | None): Sequence number guarding against stale async responses.

        Processing:
            1. Reject stale turns (`turn_seq < sess.last_turn_seq`) without mutating state.
            2. Update objective `CompetencyAssessment` honestly (never equate questions,
               silence, or bare 'yes' with independent mastery).
            3. Transition `TeachingState` explicitly (`WAITING_FOR_LEARNER_RESPONSE`,
               `WAITING_FOR_LEARNER_ACTION`, `CORRECTING`, `REEXPLAINING`, `PAUSED`, etc.).
            4. Advance objective ONLY when assessment evidence supports mastery OR the
               learner explicitly requested skipping (`NEXT_TOPIC_REQUEST`).
            5. Record conversation history and emit a sanitized execution trace log.

        Output:
            tuple[TeachingSession | None, bool]: `(updated_session, advanced)`.

        Edge Cases Considered:
            - Safely returns `(None, False)` for unknown/standalone session IDs.
            - Never advances on `SPONTANEOUS_QUESTION`, `CONFUSION`, or `CLARIFICATION_REQUEST`.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return None, False
        if turn_seq and turn_seq == sess.last_applied_turn:
            return sess, False
        if turn_seq is not None and turn_seq < sess.last_turn_seq:
            # Suppress stale state mutation/response, but NEVER discard learner evidence!
            if learner_text and learner_text.strip():
                self.record_conversation_turn(
                    session_id=session_id,
                    learner_text=learner_text.strip(),
                    tutor_reply="",
                    turn_seq=turn_seq,
                    event_id=f"{session_id}:stale:{turn_seq}",
                    answers_pending=False,
                    observed_summary=observed_summary,
                )
            print(
                f"[PEDAGOGY STALE DROPPED] session_id={session_id} "
                f"turn={turn_seq} < latest={sess.last_turn_seq} evidence_preserved=True",
                flush=True,
            )
            return sess, False

        cur = self.get_current_step(session_id)
        target = next(
            (
                step
                for step in sess.compiled_lesson_context.ordered_teaching_steps
                if step.step_id == decision.target_concept
            ),
            cur,
        )
        if decision.target_concept not in {"", "CURRENT", target.step_id}:
            decision = decision.model_copy(
                update={"assessment_status": UnderstandingStatus.UNVERIFIABLE}
            )
        assess = self.get_or_create_assessment(session_id, target)
        prior_status = assess.status
        prev_state = sess.current_teaching_state.value
        advanced = False

        if turn_seq:
            sess.last_applied_turn = turn_seq

        # Track learner intent & evidence without fabricating mastery
        if decision.intent in {
            LearnerIntent.CONCEPTUAL_ANSWER,
            LearnerIntent.COMPLETION_REPORT,
            LearnerIntent.INCORRECT_ATTEMPT,
        }:
            assess.assessment_attempts += 1

        if decision.assessment_status in {
            UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED,
            UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
            UnderstandingStatus.PARTIALLY_UNDERSTOOD,
            UnderstandingStatus.NEEDS_REVISION,
            UnderstandingStatus.NEEDS_EXPLANATION,
            UnderstandingStatus.UNVERIFIABLE,
        }:
            assess.status = decision.assessment_status
            if decision.assessment_status == UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED:
                assess.independent_successes += 1
                if observed_summary:
                    assess.practical_evidence.append(observed_summary[:120])
                elif learner_text:
                    assess.conceptual_evidence.append(learner_text[:120])
            elif decision.assessment_status == UnderstandingStatus.NEEDS_REVISION:
                assess.repeated_mistakes += 1
            elif (
                decision.assessment_status == UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE
                and decision.intent in {LearnerIntent.CONCEPTUAL_ANSWER, LearnerIntent.COMPLETION_REPORT}
                and learner_text.strip()
            ):
                assess.conceptual_evidence.append(learner_text[:120])
        if (
            decision.intent == LearnerIntent.ALREADY_ANSWERED
            and prior_status in {
                UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED,
                UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
            }
            and decision.assessment_status in {
                UnderstandingStatus.NOT_ASSESSED,
                UnderstandingStatus.UNVERIFIABLE,
            }
        ):
            assess.status = prior_status

        # Record teaching strategy so remediation avoids repeating failed approaches
        act = decision.action
        verification_actions = {
            PedagogicalAction.VERIFY_UNDERSTANDING,
            PedagogicalAction.ASK_CONCEPTUAL_QUESTION,
            PedagogicalAction.ASK_CROSS_QUESTION,
        }
        if act in verification_actions:
            assess.verification_attempts += 1
        action_needs_screen = cur.verification_strategy in {
            "OCR_AND_VISION_CHECK", "AMVE_CAMERA_CHECK"
        }
        screen_verified = (
            screen_evidence_current
            and bool(observed_summary)
            and decision.screen_result == "VERIFIED"
            and target.step_id == cur.step_id
        )
        if screen_verified:
            assess.practical_evidence.append(observed_summary[:120])
            assess.status = UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED
        evidenced_mastery = assess.status in {
            UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED,
            UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
        }
        explicit_skip = decision.intent == LearnerIntent.NEXT_TOPIC_REQUEST
        advance_actions = {
            PedagogicalAction.ADVANCE_OBJECTIVE,
            PedagogicalAction.ADVANCE_LESSON,
            PedagogicalAction.COMPLETE_SESSION,
        }
        hard_blocked_intents = {
            LearnerIntent.CONFUSION, LearnerIntent.INCORRECT_ATTEMPT,
            LearnerIntent.REPEAT_REQUEST, LearnerIntent.PAUSE_REQUEST,
        }
        answer_or_proposal = (
            (act in verification_actions and decision.intent in {
                LearnerIntent.CONCEPTUAL_ANSWER,
                LearnerIntent.COMPLETION_REPORT,
                LearnerIntent.ALREADY_ANSWERED,
            })
            or (assess.status == UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED and decision.intent == LearnerIntent.CONCEPTUAL_ANSWER)
            or act in advance_actions
            or decision.advance_proposed
            or screen_verified
        )
        should_advance = explicit_skip or (
            target.step_id == cur.step_id
            and decision.intent not in hard_blocked_intents
            and evidenced_mastery
            and answer_or_proposal
            and (not action_needs_screen or screen_verified)
        )
        if act in {
            PedagogicalAction.PROVIDE_HINT,
            PedagogicalAction.CORRECT_MISTAKE,
            PedagogicalAction.REEXPLAIN_DIFFERENTLY,
            PedagogicalAction.REVISIT_PREREQUISITE,
        }:
            if act == PedagogicalAction.PROVIDE_HINT:
                assess.hints_used += 1
            if act.value not in assess.strategies_tried:
                assess.strategies_tried.append(act.value)

        # Deterministic state transitions (waiting is a REAL runtime state!)
        if decision.intent == LearnerIntent.PAUSE_REQUEST:
            sess.current_teaching_state = TeachingState.PAUSED
            sess.session_status = "PAUSED"
        elif should_advance:
            if explicit_skip and (not evidenced_mastery or (action_needs_screen and not screen_verified)):
                assess.status = UnderstandingStatus.UNVERIFIABLE
            if cur.step_id in sess.concept_memory:
                if assess.status == UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED:
                    sess.concept_memory[cur.step_id].state = ConceptMemoryState.VERIFIED
                elif assess.status == UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE:
                    sess.concept_memory[cur.step_id].state = ConceptMemoryState.UNDERSTOOD
            self.advance_step(session_id)
            advanced = True
        elif assess.verification_attempts >= 2 and act in verification_actions:
            sess.current_teaching_state = TeachingState.REEXPLAINING
            if PedagogicalAction.REEXPLAIN_DIFFERENTLY.value not in assess.strategies_tried:
                assess.strategies_tried.append(PedagogicalAction.REEXPLAIN_DIFFERENTLY.value)
        elif act in {
            PedagogicalAction.ASK_CONCEPTUAL_QUESTION,
            PedagogicalAction.ASK_CROSS_QUESTION,
            PedagogicalAction.ASK_CLARIFYING_QUESTION,
            PedagogicalAction.WAIT_FOR_RESPONSE,
        }:
            sess.current_teaching_state = TeachingState.WAITING_FOR_LEARNER_RESPONSE
        elif act in {
            PedagogicalAction.ASSIGN_PRACTICAL_TASK,
            PedagogicalAction.DEMONSTRATE_ACTION,
            PedagogicalAction.ANNOTATE_TARGET,
            PedagogicalAction.WAIT_FOR_ACTION,
        }:
            sess.current_teaching_state = TeachingState.WAITING_FOR_LEARNER_ACTION
        elif act == PedagogicalAction.CORRECT_MISTAKE:
            sess.retry_count += 1
            sess.current_teaching_state = TeachingState.CORRECTING
        elif act in {
            PedagogicalAction.REEXPLAIN_DIFFERENTLY,
            PedagogicalAction.REVISIT_PREREQUISITE,
        }:
            sess.current_teaching_state = TeachingState.REEXPLAINING
        elif act in advance_actions:
            sess.current_teaching_state = TeachingState.WAITING_FOR_LEARNER_ACTION
        else:
            sess.current_teaching_state = TeachingState.TEACHING

        # Record concept-level evidence independently for THIS objective only
        if target.step_id not in sess.concept_memory:
            sess.concept_memory[target.step_id] = ConceptEvidenceRecord(
                concept_key=target.step_id,
                objective_id=target.step_id,
                state=ConceptMemoryState.EXPLAINED,
            )
        if decision.assessment_status == UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED:
            sess.concept_memory[target.step_id].state = ConceptMemoryState.VERIFIED
        elif (
            decision.assessment_status == UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE
            and sess.concept_memory[target.step_id].state != ConceptMemoryState.VERIFIED
        ):
            sess.concept_memory[target.step_id].state = ConceptMemoryState.UNDERSTOOD
        elif (
            decision.intent
            in {
                LearnerIntent.CONCEPTUAL_ANSWER,
                LearnerIntent.COMPLETION_REPORT,
                LearnerIntent.INCORRECT_ATTEMPT,
            }
            and sess.concept_memory[target.step_id].state == ConceptMemoryState.EXPLAINED
        ):
            sess.concept_memory[target.step_id].state = ConceptMemoryState.ATTEMPTED

        reply_text = (
            " ".join(step.say for step in decision.steps if step.say) or decision.spoken_reply
        )

        # Module 28.1: Update persistent teaching plan without equating delivery with mastery
        if sess.teaching_plan is None:
            sess.teaching_plan = build_initial_teaching_plan(
                session_id, sess.compiled_lesson_context
            )
        if decision.assessment_status == UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED:
            p_status = ActivityStatus.VERIFIED
        elif decision.assessment_status == UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE:
            p_status = ActivityStatus.UNDERSTOOD
        elif decision.intent == LearnerIntent.NEXT_TOPIC_REQUEST and advanced:
            p_status = ActivityStatus.SKIPPED
        elif decision.intent in {
            LearnerIntent.CONCEPTUAL_ANSWER,
            LearnerIntent.COMPLETION_REPORT,
            LearnerIntent.INCORRECT_ATTEMPT,
        }:
            p_status = ActivityStatus.ATTEMPTED
        else:
            p_status = ActivityStatus.DELIVERED
        plan = sess.teaching_plan
        if target.step_id != cur.step_id and not advanced:
            practice = next(
                (
                    activity
                    for activity in plan.activities
                    if activity.step_id == target.step_id
                    and activity.kind.value in {"PRACTICAL_TASK", "WORKED_EXAMPLE"}
                ),
                None,
            )
            if practice:
                practice.learner_evidence = (practice.learner_evidence + [learner_text])[-5:]
                if p_status in {
                    ActivityStatus.ATTEMPTED,
                    ActivityStatus.UNDERSTOOD,
                    ActivityStatus.VERIFIED,
                }:
                    practice.status = p_status
                plan.version += 1
        elif decision.intent == LearnerIntent.TOPIC_CHANGE and not advanced:
            suspend_active_for_branch(plan)
        else:
            if plan.suspended_activity_id:
                resume_suspended_activity(plan)
            update_plan_from_turn(
                sess.teaching_plan,
                new_status=p_status,
                learner_evidence=learner_text,
                delivered_summary=reply_text,
                allow_advance=(
                    advanced
                    or p_status
                    in {
                        ActivityStatus.DELIVERED,
                        ActivityStatus.UNDERSTOOD,
                        ActivityStatus.VERIFIED,
                    }
                ),
            )

        if advanced:
            next_step = self.get_current_step(session_id)
            sess.teaching_plan.active_activity_id = next(
                (
                    a.activity_id
                    for a in sess.teaching_plan.activities
                    if a.step_id == next_step.step_id and next_step.step_id != cur.step_id
                ),
                None,
            )

        sess.last_pedagogical_action = act.value
        sess.last_learner_intent = decision.intent.value
        sess.last_decision_rationale = decision.rationale
        if decision.spoken_reply and not advanced:
            sess.tutor_instruction = cur.instruction
            sess.learner_speech = decision.spoken_reply
            sess.last_instruction = decision.spoken_reply
        sess.state_version += 1
        self.record_conversation_turn(
            session_id=session_id,
            learner_text=learner_text,
            tutor_reply=reply_text,
            turn_seq=turn_seq or 0,
            answers_pending=decision.intent
            in {LearnerIntent.CONCEPTUAL_ANSWER, LearnerIntent.INCORRECT_ATTEMPT},
            resolved_answer=decision.intent == LearnerIntent.CONCEPTUAL_ANSWER
            and p_status in {ActivityStatus.UNDERSTOOD, ActivityStatus.VERIFIED},
            question_text=next(
                (step.say for step in reversed(decision.steps) if "?" in step.say), ""
            ),
            observed_summary=observed_summary,
        )
        print(
            f"[PEDAGOGY TRACE] session={session_id} v={sess.state_version} "
            f"obj={cur.step_id} intent={decision.intent.value} action={act.value} "
            f"assessment={assess.status.value} state={prev_state}->"
            f"{sess.current_teaching_state.value} advance={advanced} "
            f'rationale="{decision.rationale}"',
            flush=True,
        )
        return sess, advanced

    def build_compact_prompt_context(
        self,
        session_id: str,
        retrieved_bundle: Any | None = None,
        visible_labels: list[str] | None = None,
    ) -> str:
        """
        Input:
            session_id (str): Active teaching session ID.
            retrieved_bundle (RetrievedGroundingBundle | None): Optional Module 26
                relevance-ranked, token-budgeted knowledge bundle.

        Processing:
            1. Format a concise, complete conversational teaching context block including
               skill, validated `LanguageConfig`, module, lesson, objective, expected outcome,
               observable criteria, recent conversation history, and grounded knowledge.
            2. Replace arbitrary `[:280]` mid-sentence slicing with sentence-safe budgeted
               assembly carrying explicit grounding status and provenance IDs.

        Output:
            str: Token-budgeted context string for Sarvam conversational reasoning prompts.

        Edge Cases Considered:
            - Returns empty string if no matching teaching session exists.
            - Falls back cleanly to sentence-safe compiled context when no bundle is supplied.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return ""
        ctx = sess.compiled_lesson_context
        cur = self.get_current_step(session_id)
        assess = self.get_or_create_assessment(session_id, cur)
        total = len(ctx.ordered_teaching_steps)
        mem = assemble_memory_context(
            pending_questions=sess.pending_questions,
            concept_memory=sess.concept_memory,
            conversation_events=sess.conversation_events,
            legacy_history=sess.conversation_history,
            token_budget=320,
        )
        recent_turns = mem["recent_turns"]
        if retrieved_bundle is not None and getattr(retrieved_bundle, "assembled_text", ""):
            grounding_status = getattr(retrieved_bundle, "status", "UNKNOWN")
            prov_str = ", ".join(getattr(retrieved_bundle, "provenance_ids", [])[:6]) or "none"
            edu_block = str(retrieved_bundle.assembled_text)
        else:
            from backend.app.modules.m12_checkpoint3.live_retrieval import (
                RetrievedEvidenceItem,
                _split_complete_sentences,
                assemble_budgeted_context,
            )

            comp_items = [
                RetrievedEvidenceItem(
                    item_id=f"c_{i}",
                    source_kind="compiled",
                    text=sent,
                    score=1.0 - (i * 0.01),
                    provenance_id=(
                        ctx.source_knowledge_unit_ids[i % len(ctx.source_knowledge_unit_ids)]
                        if ctx.source_knowledge_unit_ids
                        else f"compiled_{i + 1}"
                    ),
                )
                for i, sent in enumerate(
                    _split_complete_sentences(ctx.relevant_educational_context)
                )
            ]
            edu_block, _, prov_ids, _ = assemble_budgeted_context(comp_items, [], token_budget=420)
            grounding_status = "COMPILED_FALLBACK_DEGRADED" if comp_items else "NONE"
            prov_str = ", ".join(prov_ids[:6]) or "none"
        obs_conds = "; ".join(cur.observable_completion_conditions[:4]) or "None listed"
        already_explained = mem["delivered_explanations"]
        pending_q = mem["pending_q"]
        concept_ev = mem["concept_evidence"]
        step_questions = [q for q in sess.pending_questions if q.objective_id == cur.step_id]
        asked_questions = [q.question_text for q in step_questions[-3:]]
        answered = [
            event.text for event in sess.conversation_events
            if event.role == "learner" and event.objective_id == cur.step_id
        ][-4:]
        stale_terms = detect_stale_instruction_conflict(cur.instruction, visible_labels)
        stale_warn = (
            f"\n- STALE CACHE WARNING: cached instruction mentions {', '.join(stale_terms)} "
            "which are NOT visible on the live screen — trust live screen elements instead!"
            if stale_terms
            else ""
        )
        susp_line = (
            f"\n- Suspended Objective: {sess.suspended_objective_id}"
            if sess.suspended_objective_id
            else ""
        )
        if sess.teaching_plan is None:
            sess.teaching_plan = build_initial_teaching_plan(session_id, ctx)
        plan_window = render_active_plan_window(sess.teaching_plan, max_upcoming=2)
        targets = "; ".join(
            f"{step.step_id}={step.required_action or step.objective}"
            for step in ctx.ordered_teaching_steps[max(0, cur.step_index - 2) : cur.step_index + 2]
        )
        plan_window += f"\nNearby evidence targets: {targets}"
        if sess.conversation_events:
            plan_window += (
                "\nInterpret the last utterance: a report of work is COMPLETION_REPORT, an answer "
                "to your question is CONCEPTUAL_ANSWER. A request for the next activity is "
                "NEXT_TOPIC_REQUEST. Use SPONTANEOUS_QUESTION only for an actual new question. "
                "Match CONCEPT to the action the learner performed, even on another step. "
                "Credit only the observed result. Never infer the method. If a practice result "
                "is visible, acknowledge it and give the next unfinished activity."
            )
        # Offer a matching requirement even when the learner acts ahead of the lesson.
        latest_learner = next(
            (event.text for event in reversed(sess.conversation_events) if event.role == "learner"),
            "",
        )
        words = set(re.findall(r"[^\W_]+", latest_learner.casefold()))
        candidates = []
        for step in ctx.ordered_teaching_steps:
            terms = set(
                re.findall(r"[^\W_]+", f"{step.objective} {step.required_action}".casefold())
            )
            matches = {word for word in words & terms if len(word) > 2}
            if len(matches) >= 2:
                candidates.append((len(matches), step.step_id, step.required_action))
        candidates.sort(reverse=True)
        if candidates and (len(candidates) == 1 or candidates[0][0] > candidates[1][0]):
            _, suggested_id, action = candidates[0]
            plan_window += (
                f"\nThe learner mentions a planned action: {suggested_id} ? {action}. "
                "If asking HOW, teach that action. If reporting success, assess that target "
                "against the latest observation. On success choose a DIFFERENT unfinished activity."
            )
        activity = sess.teaching_plan.get_activity(sess.teaching_plan.active_activity_id)
        if activity and activity.delivered_summary:
            plan_window += (
                f"\nPreviously delivered for this activity: {activity.delivered_summary}."
                f"\nChange the teaching move: {activity.misconception_remediation} "
                "Do not repeat the previous check. Use a concrete example or a different task."
            )
        plan_prefix = f"{plan_window}\n\n" if plan_window else ""
        return (
            f"{plan_prefix}"
            "ACTIVE CONVERSATIONAL LESSON CONTEXT "
            "(teach adaptively — do NOT read as a rigid script, answer spontaneous questions "
            "freely using your screen/camera view, then naturally guide back to the objective):\n"
            f"- Skill: {ctx.target_skill} (level: {ctx.learner_proficiency})\n"
            f"- Teaching Language: {ctx.language_config.teaching_language_name} "
            f"({ctx.language_config.teaching_language}, "
            f"script: {ctx.language_config.preferred_script})\n"
            f"- Module {ctx.module_index}: {ctx.module_title}\n"
            f"- Lesson {ctx.lesson_index}: {ctx.lesson_title}\n"
            f"- Current Objective ({cur.step_index}/{total}): {cur.objective}\n"
            f"- Expected Outcome: {cur.expected_post_state}\n"
            f"- Observable Completion Conditions: {obs_conds}\n"
            f"- Current Teaching State: {sess.current_teaching_state.value}\n"
            f"- Pending Question: {pending_q}\n"
            f"- Questions Already Asked (do not repeat): {asked_questions}\n"
            f"- Learner Already Answered: {answered}\n"
            f"- Verification Attempts: {assess.verification_attempts}/2; "
            "after two checks, use another teaching method if unverified.\n"
            f"- Concept Memory: {concept_ev}\n"
            f"- Already Explained (DO NOT repeat verbatim): {already_explained}"
            f"{stale_warn}{susp_line}\n"
            f"- Assessment Status: {assess.status.value} "
            f"(attempts={assess.assessment_attempts}, hints={assess.hints_used}, "
            f"mistakes={assess.repeated_mistakes})\n"
            f"- Remediation Already Tried: {', '.join(assess.strategies_tried) or 'None'}\n"
            f"- Completed Objectives: {len(sess.completed_steps)}/{total}\n"
            f"- Common Mistakes: {', '.join(ctx.common_mistakes[:5]) or 'None listed'}\n"
            f"- Grounding Status: {grounding_status} (provenance: {prov_str})\n"
            f"- Educational Evidence:\n{edu_block or 'None available'}\n"
            f"- Recent Conversation: {recent_turns or 'Session just started'}"
        )


SESSION_MANAGER = TeachingSessionManager()
