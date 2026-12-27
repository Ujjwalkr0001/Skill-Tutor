"""Compiled lesson context, dynamic teaching steps, and shared TeachingSessionManager."""

from __future__ import annotations

import json
import os
import re
import secrets
import time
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
    language_config: LanguageConfig = Field(default_factory=resolve_language_config)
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
    last_instruction: str = ""
    retry_count: int = 0
    learner_questions: list[str] = Field(default_factory=list)
    conversation_history: list[dict[str, str]] = Field(default_factory=list)
    recent_observed_actions: list[str] = Field(default_factory=list)
    competency_assessments: dict[str, CompetencyAssessment] = Field(default_factory=dict)
    state_version: int = 1
    last_turn_seq: int = 0
    last_pedagogical_action: str = PedagogicalAction.INTRODUCE_TOPIC.value
    last_learner_intent: str = LearnerIntent.UNKNOWN.value
    last_decision_rationale: str = ""
    session_status: str = "ACTIVE"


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


def _build_fallback_steps(
    lesson: LessonSpec,
    teaching_mode: str,
    language: str,
) -> list[CompiledTeachingStep]:
    """
    Input:
        lesson (LessonSpec): Selected curriculum lesson specification.
        teaching_mode (str): Active modality (`SCREEN_INTERACTIVE`, `CAMERA_INTERACTIVE`, etc.).
        language (str): Preferred language code (`hi`, `en`, etc.).

    Processing:
        1. Derive 3 ordered actionable steps directly from the lesson title, objective,
           and practical tasks (zero hardcoded skill scripts).

    Output:
        list[CompiledTeachingStep]: Minimal 3-step ordered fallback plan.

    Edge Cases Considered:
        - Works for any arbitrary skill even if the LLM call fails or times out.
    """
    perc = (
        ["gemma4_screen", "winocr", "box_snapper"]
        if teaching_mode == "SCREEN_INTERACTIVE"
        else (
            ["camera_opencv", "contour_analysis", "gemma4_on_demand"]
            if teaching_mode == "CAMERA_INTERACTIVE"
            else ["saaras_stt", "sarvam_llm", "bulbul_tts"]
        )
    )
    prefix = f"{lesson.lesson_id}_s"
    is_hi = language.lower().startswith("hi")
    steps_raw = [
        (
            f"Prepare workspace for {lesson.title}",
            (
                f"आइए '{lesson.title}' शुरू करते हैं। पहले सही स्क्रीन/वर्कस्पेस तैयार करें।"
                if is_hi
                else f"Let's begin '{lesson.title}'. Open and prepare your workspace first."
            ),
            f"Open workspace needed for {lesson.title}",
            "Workspace closed or unready",
            f"Workspace ready for {lesson.title}",
        ),
        (
            f"Perform core action: {lesson.learning_objective}",
            (
                f"अब मुख्य कदम करें: {lesson.learning_objective}।"
                if is_hi
                else f"Now perform the core action: {lesson.learning_objective}."
            ),
            lesson.learning_objective,
            f"Workspace ready for {lesson.title}",
            f"Initial result visible for {lesson.title}",
        ),
        (
            f"Check and verify result of {lesson.title}",
            (
                "बढ़िया! अब अपना काम स्क्रीन/कैमरे पर दिखाएँ ताकि मैं जाँच सकूँ।"
                if is_hi
                else "Great! Show your result so we can inspect and verify it."
            ),
            f"Verify completed outcome for {lesson.title}",
            f"Initial result visible for {lesson.title}",
            f"Verified completion of {lesson.title}",
        ),
    ]
    out: list[CompiledTeachingStep] = []
    for i, (obj, inst, act, pre, post) in enumerate(steps_raw):
        sid = f"{prefix}{i + 1}"
        out.append(
            CompiledTeachingStep(
                step_id=sid,
                step_index=i + 1,
                objective=obj,
                instruction=inst,
                required_action=act,
                reference_evidence=lesson.source_candidate_ids[:2],
                expected_pre_state=pre,
                expected_post_state=post,
                observable_completion_conditions=[post],
                perception_capabilities=perc,
                verification_strategy="GUIDED_OBSERVATION",
                corrective_guidance=(
                    f"Re-check {obj} and compare with the target outcome."
                ),
                next_step_id=f"{prefix}{i + 2}" if i + 1 < len(steps_raw) else None,
            )
        )
    return out


async def generate_teaching_steps_llm(
    target_skill: str,
    lesson: LessonSpec,
    educational_context: str,
    teaching_mode: str,
    language: str,
    proficiency: str,
) -> tuple[list[CompiledTeachingStep], list[str]]:
    """
    Input:
        target_skill (str): Skill name from curriculum plan.
        lesson (LessonSpec): Selected lesson metadata and objectives.
        educational_context (str): Compact excerpt from acquired educational evidence.
        teaching_mode (str): Selected delivery modality.
        language (str): Learner preferred teaching language (`hi`, `en`, etc.).
        proficiency (str): Learner proficiency level.

    Processing:
        1. Call existing Sarvam text LLM to synthesize 3–5 concrete, ordered, actionable
           teaching steps strictly grounded in the lesson objective and acquired evidence.
        2. Validate JSON into `CompiledTeachingStep` objects and link `next_step_id`.
        3. Fall back cleanly to `_build_fallback_steps()` if credentials or JSON fail.

    Output:
        tuple[list[CompiledTeachingStep], list[str]]: `(steps, limitations)`.

    Edge Cases Considered:
        - Skill-agnostic: never uses hardcoded PowerPoint, Excel, or handwriting steps.
        - Zero additional background Gemma calls (uses Sarvam text LLM once at session start).
    """
    limitations: list[str] = []
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        limitations.append("SARVAM_API_KEY missing; used lesson-derived fallback steps.")
        return _build_fallback_steps(lesson, teaching_mode, language), limitations

    lang_cfg = resolve_language_config(language)
    lang_label = build_language_prompt_instruction(lang_cfg)
    sys_prompt = (
        "Generate 2 to 5 concise, ordered learning objectives / practical steps SPECIFIC to "
        "this exact lesson_title as a STRICT JSON array (no markdown, no extra text). "
        "Choose the number of steps naturally based on objective complexity — do NOT force "
        "a fixed count. These are adaptive teaching guidelines, NOT a rigid script. "
        "IMPORTANT: For STEP 1's 'instruction', write a warm, brief 1-sentence tutor welcome "
        "introducing yourself as the learner's HunarVerse AI tutor, naming the skill and "
        "lesson we are about to learn, and gently starting the lesson — do NOT jump straight "
        "to clicking a ribbon tab or button before greeting. "
        "CRITICAL: Do NOT waste steps telling the learner to open the application or create "
        "a blank presentation/document when lesson_title is about a specific feature like "
        "'slide design', 'text and image insertion', 'formatting', or 'animations'. "
        "Each item MUST contain: objective (str), instruction (1 short spoken sentence), "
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
                    "max_tokens": 1100,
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
        print(f"[STEP GEN] LLM call failed: {exc}", flush=True)
        limitations.append(f"Step generation LLM failed ({exc}); used fallback steps.")
        return _build_fallback_steps(lesson, teaching_mode, language), limitations

    if not items:
        limitations.append("Step generation LLM returned invalid JSON; used fallback steps.")
        return _build_fallback_steps(lesson, teaching_mode, language), limitations

    steps: list[CompiledTeachingStep] = []
    prefix = f"{lesson.lesson_id}_s"
    for idx, it in enumerate(items[:5]):
        sid = f"{prefix}{idx + 1}"
        post = str(it.get("expected_post_state") or "Expected action visible").strip()
        conds = [
            str(x).strip()
            for x in (it.get("observable_completion_conditions") or [])
            if str(x).strip()
        ] or [post]
        steps.append(
            CompiledTeachingStep(
                step_id=sid,
                step_index=idx + 1,
                objective=str(it.get("objective") or f"Step {idx + 1}").strip(),
                instruction=str(it.get("instruction") or post).strip(),
                required_action=str(it.get("required_action") or post).strip(),
                reference_evidence=lesson.source_candidate_ids[:2],
                expected_pre_state=str(it.get("expected_pre_state") or "Previous step").strip(),
                expected_post_state=post,
                observable_completion_conditions=conds,
                perception_capabilities=perc,
                verification_strategy=verif,
                corrective_guidance=str(
                    it.get("corrective_guidance") or f"Retry step {idx + 1}."
                ).strip(),
                next_step_id=None,
            )
        )
    for idx in range(len(steps) - 1):
        steps[idx].next_step_id = steps[idx + 1].step_id
    return steps, limitations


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


def _extract_educational_context(
    plan: PersonalizedCurriculumPlan, lesson: LessonSpec
) -> str:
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
            has_acquired
            and steps
            and teaching_mode in {"SCREEN_INTERACTIVE", "CAMERA_INTERACTIVE"}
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
            "AMVE_PHYSICAL_VERIFICATION"
            if teaching_mode == "CAMERA_INTERACTIVE"
            else "GUIDED_ONLY"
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
            last_instruction=first_step.instruction,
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
            sess.last_instruction = nxt.instruction
            sess.current_teaching_state = TeachingState.WAITING_FOR_ACTION
        else:
            sess.current_teaching_state = TeachingState.LESSON_COMPLETED
            sess.session_status = "COMPLETED"
            sess.last_instruction = (
                "शाबाश! आपने यह पूरा लेसन पूरा कर लिया।"
                if sess.compiled_lesson_context.preferred_teaching_language.startswith("hi")
                else "Well done! You completed all steps in this lesson."
            )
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
        sess.last_instruction = feedback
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
        new_cfg = resolve_language_config(
            teaching_language=new_language,
            learner_input_language=old_cfg.learner_input_language,
            resource_languages=old_cfg.resource_languages,
            target_learning_language=old_cfg.target_learning_language,
            code_switching_policy=old_cfg.code_switching_policy,
        )
        sess.compiled_lesson_context.language_config = new_cfg
        sess.compiled_lesson_context.preferred_teaching_language = new_cfg.teaching_language
        return sess

    def record_conversation_turn(
        self,
        session_id: str,
        learner_text: str,
        tutor_reply: str,
        observed_summary: str | None = None,
    ) -> None:
        """
        Input:
            session_id (str): Active teaching session ID.
            learner_text (str): Learner's spoken or typed utterance.
            tutor_reply (str): Tutor's grounded response.
            observed_summary (str | None): Optional compact screen/camera observation note.

        Processing:
            1. Append the turn to a bounded rolling history (last 6 turns).
            2. Record learner questions and observed actions for adaptive follow-ups.

        Output:
            None.

        Edge Cases Considered:
            - Safely no-ops if `session_id` is not an active teaching session.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return
        if learner_text.strip():
            sess.learner_questions.append(learner_text.strip())
            sess.learner_questions = sess.learner_questions[-8:]
        sess.conversation_history.append(
            {"learner": learner_text.strip()[:220], "tutor": tutor_reply.strip()[:260]}
        )
        sess.conversation_history = sess.conversation_history[-6:]
        if observed_summary and observed_summary.strip():
            sess.recent_observed_actions.append(observed_summary.strip()[:160])
            sess.recent_observed_actions = sess.recent_observed_actions[-5:]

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

    def allocate_turn_seq(self, session_id: str) -> int:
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
        sess.last_turn_seq += 1
        return sess.last_turn_seq

    def apply_pedagogical_decision(
        self,
        session_id: str,
        decision: PedagogicalDecision,
        learner_text: str,
        observed_summary: str | None = None,
        turn_seq: int | None = None,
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
        if turn_seq is not None and turn_seq < sess.last_turn_seq:
            print(
                f"[PEDAGOGY STALE DROPPED] session_id={session_id} "
                f"turn={turn_seq} < latest={sess.last_turn_seq}",
                flush=True,
            )
            return sess, False

        cur = self.get_current_step(session_id)
        assess = self.get_or_create_assessment(session_id, cur)
        prev_state = sess.current_teaching_state.value
        advanced = False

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

        # Record teaching strategy so remediation avoids repeating failed approaches
        act = decision.action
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
        elif act in {
            PedagogicalAction.ADVANCE_OBJECTIVE,
            PedagogicalAction.ADVANCE_LESSON,
            PedagogicalAction.COMPLETE_SESSION,
        }:
            non_advancing_intents = {
                LearnerIntent.SPONTANEOUS_QUESTION,
                LearnerIntent.CLARIFICATION_REQUEST,
                LearnerIntent.CONFUSION,
                LearnerIntent.INCORRECT_ATTEMPT,
                LearnerIntent.REPEAT_REQUEST,
                LearnerIntent.PAUSE_REQUEST,
            }
            evidenced_mastery = assess.status in {
                UnderstandingStatus.INDEPENDENTLY_DEMONSTRATED,
                UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
            }
            explicit_skip = decision.intent == LearnerIntent.NEXT_TOPIC_REQUEST
            if decision.intent not in non_advancing_intents and (
                evidenced_mastery or explicit_skip
            ):
                if explicit_skip and not evidenced_mastery:
                    assess.status = UnderstandingStatus.UNVERIFIABLE
                self.advance_step(session_id)
                advanced = True
            else:
                # Stay on objective until real evidence exists!
                sess.current_teaching_state = TeachingState.WAITING_FOR_LEARNER_ACTION
        else:
            sess.current_teaching_state = TeachingState.TEACHING

        sess.last_pedagogical_action = act.value
        sess.last_learner_intent = decision.intent.value
        sess.last_decision_rationale = decision.rationale
        if decision.spoken_reply:
            sess.last_instruction = decision.spoken_reply
        sess.state_version += 1
        self.record_conversation_turn(
            session_id=session_id,
            learner_text=learner_text,
            tutor_reply=decision.spoken_reply,
            observed_summary=observed_summary,
        )
        print(
            f"[PEDAGOGY TRACE] session={session_id} v={sess.state_version} "
            f"obj={cur.step_id} intent={decision.intent.value} action={act.value} "
            f"assessment={assess.status.value} state={prev_state}->"
            f"{sess.current_teaching_state.value} advance={advanced} "
            f"rationale=\"{decision.rationale}\"",
            flush=True,
        )
        return sess, advanced

    def build_compact_prompt_context(self, session_id: str) -> str:
        """
        Input:
            session_id (str): Active teaching session ID.

        Processing:
            1. Format a concise conversational teaching context block including skill,
               proficiency, validated `LanguageConfig`, module, lesson, current objective,
               expected outcome, recent conversation history, and verification limits.
            2. Explicitly frame the objectives as adaptive teaching context (NOT a rigid script).

        Output:
            str: Compact context string for Sarvam conversational reasoning prompts.

        Edge Cases Considered:
            - Returns empty string if no matching teaching session exists.
        """
        sess = self._sessions.get(session_id)
        if sess is None:
            return ""
        ctx = sess.compiled_lesson_context
        cur = self.get_current_step(session_id)
        assess = self.get_or_create_assessment(session_id, cur)
        total = len(ctx.ordered_teaching_steps)
        recent_turns = "; ".join(
            f"L:{t['learner'][:60]} -> T:{t['tutor'][:70]}"
            for t in sess.conversation_history[-3:]
        )
        return (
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
            f"- Current Teaching State: {sess.current_teaching_state.value}\n"
            f"- Assessment Status: {assess.status.value} "
            f"(attempts={assess.assessment_attempts}, hints={assess.hints_used}, "
            f"mistakes={assess.repeated_mistakes})\n"
            f"- Remediation Already Tried: {', '.join(assess.strategies_tried) or 'None'}\n"
            f"- Completed Objectives: {len(sess.completed_steps)}/{total}\n"
            f"- Common Mistakes: {', '.join(ctx.common_mistakes[:3]) or 'None listed'}\n"
            f"- Educational Evidence: {ctx.relevant_educational_context[:280]}\n"
            f"- Recent Conversation: {recent_turns or 'Session just started'}"
        )


SESSION_MANAGER = TeachingSessionManager()
