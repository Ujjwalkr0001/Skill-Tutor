"""LLM-driven intelligent multilingual search query planner with strict validation."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.app.modules.m10_resource_discovery.config import DiscoveryConfig
from backend.app.modules.m10_resource_discovery.goal_parser import (
    LLMTextCaller,
    call_sarvam_text_llm,
)
from backend.app.modules.m10_resource_discovery.schemas import (
    LearningGoal,
    SearchPlan,
    SearchQuery,
    SearchResourceType,
)


def _extract_json_list(raw_text: str) -> list[dict[str, Any]] | None:
    """
    Input:
        raw_text (str): Raw LLM response expected to contain a JSON array or `{"queries": [...]}`.

    Processing:
        1. Strip optional markdown fences and locate JSON object/array boundaries.
        2. Return list of dicts if valid, otherwise `None`.

    Output:
        list[dict[str, Any]] | None: Parsed list of query dictionaries or `None`.

    Edge Cases Considered:
        - Safely handles truncated/malformed JSON without raising unhandled exceptions.
    """
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", cleaned, flags=re.DOTALL)
    candidate = fence.group(1) if fence else cleaned
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        s_arr = candidate.find("[")
        e_arr = candidate.rfind("]")
        if s_arr == -1 or e_arr <= s_arr:
            return None
        try:
            parsed = json.loads(candidate[s_arr : e_arr + 1])
        except json.JSONDecodeError:
            return None
    if isinstance(parsed, dict) and isinstance(parsed.get("queries"), list):
        return [x for x in parsed["queries"] if isinstance(x, dict)]
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    return None


def validate_and_dedupe_search_plan(
    goal_id: str,
    queries: list[SearchQuery],
    max_queries: int,
    planner_source: str,
    limitations: list[str] | None = None,
) -> SearchPlan:
    """
    Input:
        goal_id (str): Parent `LearningGoal.goal_id`.
        queries (list[SearchQuery]): Candidate search queries to validate.
        max_queries (int): Hard maximum query budget (default `8`).
        planner_source (str): Source label (`sarvam_llm` or `deterministic_fallback`).
        limitations (list[str] | None): Optional planner notes.

    Processing:
        1. Drop blank queries and deduplicate by normalized `(text, resource_type, language)`.
        2. Sort by ascending priority (`1` highest) and enforce `max_queries`.

    Output:
        SearchPlan: Validated, deduplicated, bounded search plan.

    Edge Cases Considered:
        - Case/whitespace duplicates collapse cleanly to a single query.
    """
    seen: set[tuple[str, str, str]] = set()
    unique: list[SearchQuery] = []
    for q in queries:
        norm_text = " ".join(q.text.strip().lower().split())
        if not norm_text:
            continue
        key = (norm_text, q.intended_resource_type.value, q.preferred_language.lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(q.model_copy(update={"text": q.text.strip()}))
    unique.sort(key=lambda item: item.priority)
    return SearchPlan(
        goal_id=goal_id,
        queries=unique[:max_queries],
        planner_source=planner_source,
        limitations=list(limitations or []),
    )


async def generate_search_plan(
    goal: LearningGoal,
    config: DiscoveryConfig,
    eligible_providers: list[str],
    missing_competencies: list[str] | None = None,
    missing_evidence_requirements: list[str] | None = None,
    llm_caller: LLMTextCaller | None = None,
) -> SearchPlan:
    """
    Input:
        goal (LearningGoal): Structured learning goal.
        config (DiscoveryConfig): Search budget (`max_queries`) and Sarvam config.
        eligible_providers (list[str]): Names of currently configured search providers.
        missing_competencies (list[str] | None): Optional targeted gaps for supplementary calls.
        missing_evidence_requirements (list[str] | None): Optional missing modalities/references.
        llm_caller (LLMTextCaller | None): Optional injected async LLM caller for testing.

    Processing:
        1. Build structured prompt asking LLM for concise queries covering concepts,
           practical demonstrations, and reference examples (zero hardcoded skill mappings).
        2. Validate JSON strictly into `SearchQuery` items.
        3. Fall back to minimal generic goal-based queries ONLY if LLM is unavailable/invalid.
        4. Deduplicate and enforce `config.max_queries`.

    Output:
        SearchPlan: Validated, bounded search plan ready for concurrent execution.

    Edge Cases Considered:
        - Invalid resource types default safely to `SearchResourceType.WEB`.
        - Never exceeds `config.max_queries`.
    """
    skill = goal.target_skill.strip() or goal.raw_goal.strip()
    lang = (
        goal.preferred_resource_languages[0]
        if goal.preferred_resource_languages
        else (goal.teaching_language or "en")
    )
    level = goal.desired_proficiency or "beginner"
    limitations: list[str] = []

    system_prompt = (
        "Generate a STRICT JSON array of up to "
        f"{config.max_queries} search queries for educational resource discovery. "
        "No prose, no markdown. Each item must have: text (str), "
        "intended_resource_type (web|document|video|image|audio), "
        "preferred_language (str), search_purpose (str), target_competency (str), priority (1-5)."
    )
    user_prompt = json.dumps(
        {
            "target_skill": skill,
            "desired_proficiency": level,
            "target_competencies": missing_competencies or goal.target_competencies,
            "missing_evidence_requirements": missing_evidence_requirements or [],
            "preferred_languages": goal.preferred_resource_languages or [lang],
            "constraints": goal.constraints,
            "explicit_requirements": goal.explicit_requirements,
        },
        ensure_ascii=False,
    )

    raw_items: list[dict[str, Any]] | None = None
    planner_source = "deterministic_fallback"
    try:
        if llm_caller is not None:
            raw_resp = await llm_caller(system_prompt, user_prompt)
            raw_items = _extract_json_list(raw_resp)
            planner_source = "llm_injected"
        elif config.sarvam_api_key:
            raw_resp = await call_sarvam_text_llm(system_prompt, user_prompt, config)
            raw_items = _extract_json_list(raw_resp)
            planner_source = "sarvam_llm"
        else:
            limitations.append("SARVAM_API_KEY missing; used generic minimal query plan.")
    except Exception as exc:
        limitations.append(f"Search planner LLM failed ({exc}); used generic minimal query plan.")

    queries: list[SearchQuery] = []
    if raw_items:
        for idx, item in enumerate(raw_items):
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            rt_raw = str(item.get("intended_resource_type") or "web").strip().lower()
            try:
                rtype = SearchResourceType(rt_raw)
            except ValueError:
                rtype = SearchResourceType.WEB
            prio_raw = item.get("priority", 2)
            prio = int(prio_raw) if isinstance(prio_raw, int) and 1 <= prio_raw <= 5 else 2
            queries.append(
                SearchQuery(
                    query_id=f"q_{idx + 1}",
                    text=text,
                    intended_resource_type=rtype,
                    preferred_language=str(item.get("preferred_language") or lang),
                    search_purpose=str(item.get("search_purpose") or "learning_resource"),
                    target_competency=str(item.get("target_competency") or skill),
                    priority=prio,
                    eligible_providers=list(eligible_providers),
                )
            )

    if not queries:
        planner_source = "deterministic_fallback"
        focus = (
            ", ".join(missing_competencies[:2]) if missing_competencies else skill
        )
        queries = [
            SearchQuery(
                query_id="q_1",
                text=f"{focus} {level} tutorial guide",
                intended_resource_type=SearchResourceType.WEB,
                preferred_language=lang,
                search_purpose="conceptual_explanation",
                target_competency=focus,
                priority=1,
                eligible_providers=list(eligible_providers),
            ),
            SearchQuery(
                query_id="q_2",
                text=f"{focus} {level} step by step demonstration",
                intended_resource_type=SearchResourceType.VIDEO,
                preferred_language=lang,
                search_purpose="practical_demonstration",
                target_competency=focus,
                priority=2,
                eligible_providers=list(eligible_providers),
            ),
        ]

    return validate_and_dedupe_search_plan(
        goal_id=goal.goal_id,
        queries=queries,
        max_queries=config.max_queries,
        planner_source=planner_source,
        limitations=limitations,
    )
