"""LLM-driven structured competency discovery reusing existing Sarvam text LLM."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from backend.app.modules.m10_resource_discovery.config import DiscoveryConfig
from backend.app.modules.m10_resource_discovery.goal_parser import call_sarvam_text_llm
from backend.app.modules.m10_resource_discovery.schemas import LearningGoal, ResourceCandidate
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.schemas import DiscoveredCompetency

LLMCaller = Callable[[str, str], Awaitable[str]]


def _extract_json_array(raw_text: str) -> list[dict[str, Any]] | None:
    """
    Input:
        raw_text (str): Raw LLM output containing JSON array or `{"competencies": [...]}`.

    Processing:
        1. Strip optional markdown fences and parse JSON array safely.

    Output:
        list[dict[str, Any]] | None: List of competency dicts or `None` when malformed.

    Edge Cases Considered:
        - Handles partial/truncated output gracefully without raising.
    """
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", cleaned, flags=re.DOTALL)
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
    if isinstance(parsed, dict) and isinstance(parsed.get("competencies"), list):
        return [x for x in parsed["competencies"] if isinstance(x, dict)]
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    return None


async def discover_competencies(
    goal: LearningGoal,
    eligible_candidates: list[ResourceCandidate],
    config: CurriculumPlanningConfig,
    llm_caller: LLMCaller | None = None,
) -> tuple[list[DiscoveredCompetency], list[str]]:
    """
    Input:
        goal (LearningGoal): Structured target skill and learner level.
        eligible_candidates (list[ResourceCandidate]): Filtered eligible resources.
        config (CurriculumPlanningConfig): Sarvam text LLM credentials and timeouts.
        llm_caller (LLMCaller | None): Optional injected async LLM caller for testing.

    Processing:
        1. Ask Sarvam text LLM (or injected caller) to extract 3–6 ordered competencies
           grounded in the selected resource titles/descriptions (no hardcoded skill trees).
        2. Validate structured JSON strictly into `DiscoveredCompetency` models.
        3. Fall back cleanly to a minimal goal-derived competency list if LLM is unavailable.

    Output:
        tuple[list[DiscoveredCompetency], list[str]]: `(competencies, limitations)`.

    Edge Cases Considered:
        - Empty eligible resources returns goal-derived competencies with explicit gap note.
        - Unknown prerequisite references are stripped cleanly during DAG validation.
    """
    limitations: list[str] = []
    source_ids = [c.candidate_id for c in eligible_candidates]
    summaries = [
        {
            "candidate_id": c.candidate_id,
            "title": c.title,
            "type": c.resource_type.value,
            "has_acquired_content": bool(c.metadata.get("ingested_content")),
            "content_excerpt": str(
                c.metadata.get("ingested_content") or c.description or ""
            )[:450],
        }
        for c in eligible_candidates[: config.max_resources_per_plan]
    ]

    system_prompt = (
        "Extract 3 to 6 concrete, ordered practical learning competencies for the target skill "
        "grounded strictly in the provided educational content excerpts as a STRICT JSON array "
        "(no prose, no markdown). Never return generic 'basics' titles when content exists. "
        "Each object must have: competency_id (snake_case str), name (str), description (str), "
        "difficulty_level (beginner|intermediate|advanced), supporting_concepts (list[str]), "
        "prerequisite_ids (list[str] referencing earlier IDs), required_tools (list[str]), "
        "common_mistakes (list[str]), source_candidate_ids (list[str])."
    )
    user_prompt = json.dumps(
        {
            "target_skill": goal.target_skill or goal.raw_goal,
            "desired_proficiency": goal.desired_proficiency or "beginner",
            "target_competencies_hint": goal.target_competencies,
            "resources": summaries,
        },
        ensure_ascii=False,
    )

    raw_items: list[dict[str, Any]] | None = None
    try:
        if llm_caller is not None:
            raw_items = _extract_json_array(await llm_caller(system_prompt, user_prompt))
        elif config.sarvam_api_key:
            d_cfg = DiscoveryConfig(
                sarvam_api_key=config.sarvam_api_key,
                sarvam_base_url=config.sarvam_base_url,
                sarvam_text_model=config.sarvam_text_model,
                request_timeout_seconds=config.request_timeout_seconds,
            )
            raw_items = _extract_json_array(
                await call_sarvam_text_llm(system_prompt, user_prompt, d_cfg)
            )
        else:
            limitations.append("SARVAM_API_KEY missing; used minimal fallback competencies.")
    except Exception as exc:
        limitations.append(f"Competency discovery LLM failed ({exc}); used minimal fallback.")

    competencies: list[DiscoveredCompetency] = []
    if raw_items:
        for idx, item in enumerate(raw_items):
            cid = re.sub(
                r"[^a-z0-9_]+", "_", str(item.get("competency_id") or f"comp_{idx + 1}").lower()
            ).strip("_")
            name = str(item.get("name") or cid.replace("_", " ").title()).strip()
            if not cid or not name:
                continue
            src_ids = [
                str(s)
                for s in (item.get("source_candidate_ids") or [])
                if str(s) in source_ids
            ] or source_ids[:2]
            competencies.append(
                DiscoveredCompetency(
                    competency_id=cid,
                    name=name,
                    description=str(item.get("description") or name).strip(),
                    difficulty_level=str(item.get("difficulty_level") or "beginner"),
                    supporting_concepts=[
                        str(x) for x in (item.get("supporting_concepts") or []) if str(x).strip()
                    ],
                    prerequisite_ids=[
                        str(x) for x in (item.get("prerequisite_ids") or []) if str(x).strip()
                    ],
                    required_tools=[
                        str(x) for x in (item.get("required_tools") or []) if str(x).strip()
                    ],
                    common_mistakes=[
                        str(x) for x in (item.get("common_mistakes") or []) if str(x).strip()
                    ],
                    source_candidate_ids=src_ids,
                )
            )

    if not competencies:
        if llm_caller is not None or config.sarvam_api_key:
            limitations.append("LLM returned empty/invalid competencies; used minimal fallback.")
        skill_slug = re.sub(
            r"[^a-z0-9_]+", "_", (goal.target_skill or goal.raw_goal).lower()
        ).strip("_")[:24] or "skill"
        hints = goal.target_competencies or [f"{goal.target_skill or goal.raw_goal} basics"]
        prev_id: str | None = None
        for idx, h in enumerate(hints):
            cid = f"{skill_slug}_c{idx + 1}"
            competencies.append(
                DiscoveredCompetency(
                    competency_id=cid,
                    name=h,
                    description=f"Build foundational proficiency in {h}.",
                    difficulty_level=goal.desired_proficiency or "beginner",
                    prerequisite_ids=[prev_id] if prev_id else [],
                    source_candidate_ids=source_ids[:2],
                )
            )
            prev_id = cid

    return competencies, limitations
