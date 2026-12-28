"""Module 28.1: Persistent, adaptive, session-scoped teaching plan engine.

Keeps the full lesson plan in `TeachingSession` (persisted automatically via Module 27's
`NeonSessionStore` JSONB snapshot) while injecting only a compact, token-budgeted window
of the active activity, suspended branch, and next upcoming activities into the LLM prompt.
"""

from __future__ import annotations

import time
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ActivityKind(StrEnum):
    """Distinct pedagogical activity types selected dynamically per step."""

    EXPLAIN = "EXPLAIN"
    WORKED_EXAMPLE = "WORKED_EXAMPLE"
    DEMONSTRATE = "DEMONSTRATE"
    PRACTICAL_TASK = "PRACTICAL_TASK"
    DIAGNOSTIC_CHECK = "DIAGNOSTIC_CHECK"
    REMEDIATION = "REMEDIATION"


class ActivityStatus(StrEnum):
    """Lifecycle states separating explanation delivery from demonstrated mastery."""

    PLANNED = "PLANNED"
    DELIVERED = "DELIVERED"
    ATTEMPTED = "ATTEMPTED"
    UNDERSTOOD = "UNDERSTOOD"
    VERIFIED = "VERIFIED"
    SKIPPED = "SKIPPED"
    INTERRUPTED = "INTERRUPTED"
    SUSPENDED = "SUSPENDED"


class TeachingActivity(BaseModel):
    """Single goal-oriented teaching activity inside a persistent session plan."""

    activity_id: str
    step_id: str
    kind: ActivityKind
    title: str
    teaching_intention: str
    key_points: list[str] = Field(default_factory=list)
    expected_evidence: str = "Relevant learner response or observable screen/camera action"
    misconception_remediation: str = "Switch strategy: simpler analogy, hint, or example."
    depends_on: list[str] = Field(default_factory=list)
    status: ActivityStatus = ActivityStatus.PLANNED
    delivered_summary: str = ""
    learner_evidence: list[str] = Field(default_factory=list)
    attempts: int = 0


class PersistentTeachingPlan(BaseModel):
    """Versioned session-specific teaching plan persisted outside the LLM prompt window."""

    plan_id: str
    session_id: str
    version: int = 1
    curriculum_id: str
    lesson_id: str
    active_activity_id: str | None = None
    suspended_activity_id: str | None = None
    activities: list[TeachingActivity] = Field(default_factory=list)
    completion_criteria: list[str] = Field(default_factory=list)
    updated_at: float = Field(default_factory=time.time)

    def get_activity(self, activity_id: str | None) -> TeachingActivity | None:
        """
        Input:
            activity_id (str | None): Target activity identifier.

        Processing:
            1. Locate matching `TeachingActivity` linearly (bounded small plan).

        Output:
            TeachingActivity | None: Matching activity or `None`.

        Edge Cases Considered:
            - Returns `None` cleanly when `activity_id` is empty or absent.
        """
        if not activity_id:
            return None
        for act in self.activities:
            if act.activity_id == activity_id:
                return act
        return None


def build_initial_teaching_plan(
    session_id: str,
    compiled_ctx: Any,
) -> PersistentTeachingPlan:
    """
    Input:
        session_id (str): Authoritative teaching session identifier.
        compiled_ctx (CompiledLessonContext): Compiled lesson context with ordered steps.

    Processing:
        1. Derive structured, skill-agnostic activities per step from the existing
           curriculum step objective, expected outcome, completion criteria, and mistakes.
        2. Link sequential dependencies (`EXPLAIN -> PRACTICAL_TASK/DEMONSTRATE -> CHECK`).
        3. Avoid hardcoded app scripts and require zero extra LLM calls.

    Output:
        PersistentTeachingPlan: Versioned plan initialized at the first `PLANNED` activity.

    Edge Cases Considered:
        - Handles single-step or empty-step contexts cleanly without raising.
    """
    activities: list[TeachingActivity] = []
    mistakes = list(getattr(compiled_ctx, "common_mistakes", []) or [])
    remediation_hint = (
        f"Watch for common mistake: {mistakes[0]}."
        if mistakes
        else str(
            getattr(
                compiled_ctx,
                "corrective_feedback_strategy",
                "Re-explain with a simpler analogy and ask one targeted check question.",
            )
        )
    )
    prev_tail: str | None = None
    mode = str(getattr(compiled_ctx, "selected_teaching_mode", "SCREEN_INTERACTIVE"))
    practice_kind = (
        ActivityKind.PRACTICAL_TASK
        if mode in {"SCREEN_INTERACTIVE", "CAMERA_INTERACTIVE"}
        else ActivityKind.WORKED_EXAMPLE
    )

    for step in getattr(compiled_ctx, "ordered_teaching_steps", []) or []:
        sid = step.step_id
        obj = str(step.objective or "").strip() or f"Step {step.step_index}"
        conds = list(step.observable_completion_conditions or [])
        exp_ev = (
            "; ".join(conds[:3])
            if conds
            else str(step.expected_post_state or "Learner demonstrates understanding.")
        )

        a_exp_id = f"{sid}_explain"
        a_prac_id = f"{sid}_practice"
        a_chk_id = f"{sid}_check"

        a_exp = TeachingActivity(
            activity_id=a_exp_id,
            step_id=sid,
            kind=ActivityKind.EXPLAIN,
            title=f"Explain: {obj}",
            teaching_intention=(
                f"Introduce '{obj}' clearly, explaining WHY it matters using live context."
            ),
            key_points=[str(step.instruction or obj)],
            expected_evidence="Learner engages or asks clarifying doubts.",
            misconception_remediation=remediation_hint,
            depends_on=[prev_tail] if prev_tail else [],
        )
        a_prac = TeachingActivity(
            activity_id=a_prac_id,
            step_id=sid,
            kind=practice_kind,
            title=f"Practice: {step.required_action or obj}",
            teaching_intention=(
                f"Guide learner to perform '{step.required_action or obj}' step-by-step "
                "and wait for observable action or input."
            ),
            key_points=[str(step.expected_pre_state or ""), str(step.expected_post_state or "")],
            expected_evidence=exp_ev,
            misconception_remediation=str(step.corrective_guidance or remediation_hint),
            depends_on=[a_exp_id],
        )
        a_chk = TeachingActivity(
            activity_id=a_chk_id,
            step_id=sid,
            kind=ActivityKind.DIAGNOSTIC_CHECK,
            title=f"Check understanding: {obj}",
            teaching_intention=(
                f"Ask one targeted conceptual or practical check for '{obj}' before moving on."
            ),
            key_points=[exp_ev],
            expected_evidence=exp_ev,
            misconception_remediation=remediation_hint,
            depends_on=[a_prac_id],
        )
        activities.extend([a_exp, a_prac, a_chk])
        prev_tail = a_chk_id

    return PersistentTeachingPlan(
        plan_id=f"plan_{session_id}",
        session_id=session_id,
        version=1,
        curriculum_id=str(getattr(compiled_ctx, "curriculum_id", "")),
        lesson_id=str(getattr(compiled_ctx, "lesson_id", "")),
        active_activity_id=activities[0].activity_id if activities else None,
        activities=activities,
        completion_criteria=list(getattr(compiled_ctx, "critical_success_criteria", []) or []),
    )


def suspend_active_for_branch(plan: PersistentTeachingPlan) -> TeachingActivity | None:
    """
    Input:
        plan (PersistentTeachingPlan): Active teaching plan.

    Processing:
        1. Save `active_activity_id` into `suspended_activity_id` and mark it `SUSPENDED`
           so a temporary learner detour never destroys the original teaching intention.

    Output:
        TeachingActivity | None: The suspended activity, or `None` if no active activity exists.

    Edge Cases Considered:
        - Preserves existing `suspended_activity_id` if already suspended.
    """
    cur = plan.get_activity(plan.active_activity_id)
    if cur is None:
        return None
    if plan.suspended_activity_id is None:
        plan.suspended_activity_id = cur.activity_id
    cur.status = ActivityStatus.SUSPENDED
    plan.version += 1
    plan.updated_at = time.time()
    return cur


def resume_suspended_activity(plan: PersistentTeachingPlan) -> TeachingActivity | None:
    """
    Input:
        plan (PersistentTeachingPlan): Active teaching plan.

    Processing:
        1. Restore `suspended_activity_id` back to `active_activity_id` as `PLANNED`.

    Output:
        TeachingActivity | None: Resumed activity or `None` if nothing was suspended.

    Edge Cases Considered:
        - Safe no-op when `suspended_activity_id` is `None`.
    """
    susp = plan.get_activity(plan.suspended_activity_id)
    if susp is None:
        return None
    susp.status = ActivityStatus.PLANNED
    plan.active_activity_id = susp.activity_id
    plan.suspended_activity_id = None
    plan.version += 1
    plan.updated_at = time.time()
    return susp


def update_plan_from_turn(
    plan: PersistentTeachingPlan,
    new_status: ActivityStatus,
    learner_evidence: str = "",
    delivered_summary: str = "",
    allow_advance: bool = False,
) -> tuple[bool, bool]:
    """
    Input:
        plan (PersistentTeachingPlan): Session teaching plan to update.
        new_status (ActivityStatus): Resulting status for the active activity.
        learner_evidence (str): Optional learner answer or observation note.
        delivered_summary (str): Optional brief summary of what the tutor just taught.
        allow_advance (bool): True ONLY when progression evidence/skip permits moving on.

    Processing:
        1. Update active activity status without equating `DELIVERED` with `UNDERSTOOD`/`VERIFIED`.
        2. Record delivered summary and learner evidence.
        3. When `allow_advance` is True and status is terminal (`UNDERSTOOD`, `VERIFIED`,
           or `SKIPPED`), move `active_activity_id` to the next `PLANNED` activity.

    Output:
        tuple[bool, bool]: `(advanced_activity, plan_completed)`.

    Edge Cases Considered:
        - Never skips uncompleted dependencies when `allow_advance` is False.
    """
    cur = plan.get_activity(plan.active_activity_id)
    if cur is None:
        return False, True

    cur.status = new_status
    if delivered_summary.strip():
        cur.delivered_summary = delivered_summary.strip()[:200]
    if learner_evidence.strip():
        cur.learner_evidence.append(learner_evidence.strip()[:160])
        cur.learner_evidence = cur.learner_evidence[-5:]
    if new_status in {ActivityStatus.ATTEMPTED, ActivityStatus.UNDERSTOOD, ActivityStatus.VERIFIED}:
        cur.attempts += 1

    advanced = False
    plan_completed = False
    terminal = {ActivityStatus.UNDERSTOOD, ActivityStatus.VERIFIED, ActivityStatus.SKIPPED}
    explanation_finished = (
        cur.kind == ActivityKind.EXPLAIN and new_status == ActivityStatus.DELIVERED
    )
    if allow_advance and (new_status in terminal or explanation_finished):
        nxt = next(
            (
                a
                for a in plan.activities
                if a.step_id == cur.step_id and a.status == ActivityStatus.PLANNED
            ),
            None,
        )
        if nxt is not None:
            plan.active_activity_id = nxt.activity_id
            advanced = True
        else:
            plan_completed = all(
                a.step_id == cur.step_id or a.status != ActivityStatus.PLANNED
                for a in plan.activities
            )
            if plan_completed:
                plan.active_activity_id = None

    plan.version += 1
    plan.updated_at = time.time()
    return advanced, plan_completed


def render_active_plan_window(
    plan: PersistentTeachingPlan | None,
    max_upcoming: int = 2,
) -> str:
    """
    Input:
        plan (PersistentTeachingPlan | None): Persistent session teaching plan.
        max_upcoming (int): Number of upcoming planned activities to preview.

    Processing:
        1. Keep the FULL plan outside the LLM context window.
        2. Render only active activity intention, suspended branch (if any),
           completed count, and the next `max_upcoming` activities.

    Output:
        str: Compact plan window string for prompt injection (empty if plan is `None`).

    Edge Cases Considered:
        - Safe on empty or completed plans.
    """
    if plan is None:
        return ""
    done_cnt = sum(
        1
        for a in plan.activities
        if a.status in {ActivityStatus.UNDERSTOOD, ActivityStatus.VERIFIED, ActivityStatus.SKIPPED}
    )
    total = len(plan.activities)
    cur = plan.get_activity(plan.active_activity_id)
    susp = plan.get_activity(plan.suspended_activity_id)
    upcoming = [
        f"{a.kind.value}:{a.title}"
        for a in plan.activities
        if a.status == ActivityStatus.PLANNED and a.activity_id != plan.active_activity_id
    ][: max(0, max_upcoming)]

    lines = [
        f"ACTIVE TEACHING PLAN (v{plan.version}, progress={done_cnt}/{total}):",
    ]
    if cur is not None:
        lines.append(f"- Active Activity [{cur.kind.value} | {cur.status.value}]: {cur.title}")
        lines.append(f"- Teaching Intention: {cur.teaching_intention}")
        lines.append(f"- Expected Evidence: {cur.expected_evidence}")
        lines.append(f"- Activity details: {', '.join(filter(None, cur.key_points))}")
        lines.append(f"- If Stuck/Wrong: {cur.misconception_remediation}")
    else:
        lines.append("- Active Activity: All planned activities completed! Summarize and wrap up.")
    if susp is not None:
        lines.append(f"- Suspended Activity (resume after detour): {susp.title}")
    if upcoming:
        lines.append(f"- Upcoming Next: {' -> '.join(upcoming)}")
    return "\n".join(lines)
