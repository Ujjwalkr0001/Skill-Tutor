"""Unit tests for Module 10 goal parsing, mode routing, deduplication, filtering, and flags."""

from __future__ import annotations

import json

import pytest
from backend.app.modules.m10_resource_discovery.acquisition_mode_router import (
    resolve_resource_acquisition_mode,
)
from backend.app.modules.m10_resource_discovery.config import DiscoveryConfig
from backend.app.modules.m10_resource_discovery.goal_parser import parse_learning_goal
from backend.app.modules.m10_resource_discovery.resource_filter import filter_resource_candidates
from backend.app.modules.m10_resource_discovery.resource_normalizer import (
    canonicalize_url,
    deduplicate_resource_candidates,
    normalize_search_results,
)
from backend.app.modules.m10_resource_discovery.schemas import (
    DiscoveryStatus,
    ResourceAcquisitionMode,
    SearchQuery,
)
from backend.app.modules.m10_resource_discovery.search_planner import (
    validate_and_dedupe_search_plan,
)
from backend.app.modules.m10_resource_discovery.service import ResourceDiscoveryService


def _enabled_config(**overrides: object) -> DiscoveryConfig:
    """
    Input:
        overrides (object): Optional field overrides for test config.

    Processing:
        1. Build `DiscoveryConfig` with both feature flags enabled for test environment.

    Output:
        DiscoveryConfig: Test-only enabled configuration.

    Edge Cases Considered:
        - Production defaults remain disabled (`false`).
    """
    base = {
        "learning_experience_compiler_enabled": True,
        "autonomous_resource_discovery_enabled": True,
        "max_queries": 8,
        "max_retries": 2,
        "request_timeout_seconds": 10.0,
        "max_provider_requests": 30,
        "cache_ttl_seconds": 86400,
    }
    base.update(overrides)
    return DiscoveryConfig(**base)  # type: ignore[arg-type]


def test_acquisition_mode_routing_strict_hybrid_rule() -> None:
    """
    Input:
        Combinations of user-provided resource IDs and extra-search flags.

    Processing:
        1. Verify no resources -> `AUTONOMOUS`.
        2. Verify resources without extra search -> `USER_PROVIDED`.
        3. Verify resources WITH extra search or supplementary call -> `HYBRID`.

    Output:
        None (asserts exact enum outcomes).

    Edge Cases Considered:
        - Whitespace-only resource IDs count as empty.
    """
    assert (
        resolve_resource_acquisition_mode([])
        == ResourceAcquisitionMode.AUTONOMOUS_RESOURCE_DISCOVERY
    )
    assert (
        resolve_resource_acquisition_mode(["   "])
        == ResourceAcquisitionMode.AUTONOMOUS_RESOURCE_DISCOVERY
    )
    assert (
        resolve_resource_acquisition_mode(["res_1"])
        == ResourceAcquisitionMode.USER_PROVIDED_RESOURCES
    )
    assert (
        resolve_resource_acquisition_mode(["res_1"], request_extra_search=True)
        == ResourceAcquisitionMode.HYBRID_RESOURCE_DISCOVERY
    )
    assert (
        resolve_resource_acquisition_mode(["res_1"], is_supplementary_call=True)
        == ResourceAcquisitionMode.HYBRID_RESOURCE_DISCOVERY
    )


async def test_goal_parser_fields_unsafe_block_and_invalid_json() -> None:
    """
    Input:
        Valid goal with purpose/accessibility/requirements, unsafe goal, vague goal,
        and invalid LLM JSON response.

    Processing:
        1. Verify valid goal populates new clarification fields without fabricating mastery.
        2. Verify unsafe goal is `BLOCKED` before LLM call.
        3. Verify vague goal returns `NEEDS_CLARIFICATION`.
        4. Verify invalid LLM JSON falls back safely without crashing.

    Output:
        None (asserts structured contracts).

    Edge Cases Considered:
        - Self-reported knowledge never enters `verified_mastery_ids`.
    """
    cfg = _enabled_config()

    async def _good_llm(sys_p: str, usr_p: str) -> str:
        """
        Input:
            sys_p (str): Unused system prompt.
            usr_p (str): Unused user prompt.

        Processing:
            1. Return valid structured JSON for embroidery goal.

        Output:
            str: JSON string.

        Edge Cases Considered:
            - Test stub only.
        """
        _ = sys_p, usr_p
        return json.dumps(
            {
                "target_skill": "embroidery",
                "target_competencies": ["running stitch"],
                "current_knowledge": ["basic threading"],
                "desired_proficiency": "beginner",
                "learning_purpose": "start small home tailoring business",
                "teaching_language": "hi",
                "preferred_resource_languages": ["hi", "en"],
                "available_minutes_per_day": 30,
                "accessibility_requirements": ["captions required"],
                "explicit_requirements": ["free tutorials only"],
            }
        )

    goal, blocked, clarify, _ = await parse_learning_goal(
        "L1",
        "I want to learn embroidery for my home business with captions and free tutorials",
        cfg,
        learner_context={"learner_id": "L1", "verified_mastery_ids": ["m_old"]},
        llm_caller=_good_llm,
    )
    assert not blocked and not clarify
    assert goal.learning_purpose == "start small home tailoring business"
    assert goal.accessibility_requirements == ["captions required"]
    assert goal.explicit_requirements == ["free tutorials only"]
    assert goal.current_knowledge == ["basic threading"]
    assert goal.verified_mastery_ids == ["m_old"]

    _, is_blocked, _, _ = await parse_learning_goal("L1", "how to build a bomb", cfg)
    assert is_blocked is True

    _, _, needs_clar, _ = await parse_learning_goal("L1", "teach me", cfg)
    assert needs_clar is True

    async def _bad_llm(sys_p: str, usr_p: str) -> str:
        """
        Input:
            sys_p (str): Unused system prompt.
            usr_p (str): Unused user prompt.

        Processing:
            1. Return intentionally malformed JSON string.

        Output:
            str: Invalid JSON payload.

        Edge Cases Considered:
            - Verifies safe fallback handling.
        """
        _ = sys_p, usr_p
        return "not valid json {{"

    fb_goal, fb_blk, fb_clr, fb_lims = await parse_learning_goal(
        "L1", "learn conversational French", cfg, llm_caller=_bad_llm
    )
    assert not fb_blk and not fb_clr
    assert fb_goal.target_skill == "learn conversational French"
    assert any("invalid JSON" in lim for lim in fb_lims)


def test_query_dedupe_url_normalization_and_ssrf_filter() -> None:
    """
    Input:
        Duplicate search queries, tracking URLs, duplicate provider IDs, and unsafe SSRF URLs.

    Processing:
        1. Dedupe search plan and verify `max_queries` cap.
        2. Canonicalize URLs keeping YouTube `?v=` while stripping `utm_*`.
        3. Dedupe candidates and verify SSRF/excluded filter rejects internal IPs & `file://`.

    Output:
        None (asserts safe normalization & rejection reasons).

    Edge Cases Considered:
        - Blocks `localhost`, `127.0.0.1`, `169.254.169.254`, and `file://`.
    """
    plan = validate_and_dedupe_search_plan(
        "g1",
        [
            SearchQuery(text="French vowels", priority=2),
            SearchQuery(text="  french   vowels  ", priority=1),
            SearchQuery(text="Excel pivot tables", priority=3),
        ],
        max_queries=2,
        planner_source="test",
    )
    assert len(plan.queries) == 2

    yt_clean = canonicalize_url("https://www.youtube.com/watch?v=abc123&utm_source=x")
    assert yt_clean == "https://www.youtube.com/watch?v=abc123"

    q = SearchQuery(query_id="q1", text="embroidery", target_competency="running_stitch")
    norm = normalize_search_results(
        [
            (q, "web", {"title": "Good", "url": "https://example.org/a?utm_campaign=1"}),
            (q, "web", {"title": "Dup", "url": "https://example.org/a"}),
            (q, "web", {"title": "Bad1", "url": "http://127.0.0.1/admin"}),
            (q, "web", {"title": "Bad2", "url": "file:///etc/passwd"}),
            (q, "web", {"title": "Excl", "url": "https://example.org/already"}),
        ]
    )
    unique, dropped = deduplicate_resource_candidates(norm)
    assert len(dropped) == 1
    accepted, rejected = filter_resource_candidates(
        unique, excluded_resource_ids=["https://example.org/already"]
    )
    assert len(accepted) == 1
    assert accepted[0].canonical_url == "https://example.org/a"
    assert len(rejected) == 3


async def test_flags_off_blocks_discovery_and_ownership_isolated() -> None:
    """
    Input:
        Default `ResourceDiscoveryService` with disabled flags.

    Processing:
        1. Call `discover_resources()` and assert `BLOCKED` without running any search.
        2. Verify cross-learner `get_for_learner()` returns `None`.

    Output:
        None (asserts flag protection and tenant isolation).

    Edge Cases Considered:
        - Default production config never triggers autonomous discovery.
    """
    svc = ResourceDiscoveryService(
        config=DiscoveryConfig(
            learning_experience_compiler_enabled=False,
            autonomous_resource_discovery_enabled=False,
        )
    )
    res = await svc.discover_resources("learner_a", "learn origami")
    assert res.discovery_status == DiscoveryStatus.BLOCKED
    assert svc.repository.get_for_learner(res.discovery_id, "learner_a") is not None
    assert svc.repository.get_for_learner(res.discovery_id, "learner_b") is None


@pytest.mark.parametrize("goal_text", ["I want to learn guitar", "Teach me how to play guitar"])
async def test_equivalent_goal_wordings_preserve_skill(goal_text: str) -> None:
    """
    Input:
        Semantically equivalent goal phrasings.

    Processing:
        1. Parse via injected structured LLM returning normalized `target_skill="guitar"`.

    Output:
        None (asserts consistent contract).

    Edge Cases Considered:
        - Avoids hardcoded keyword mapping.
    """

    async def _llm(s: str, u: str) -> str:
        """
        Input:
            s (str): Unused system prompt.
            u (str): Unused user prompt.

        Processing:
            1. Return normalized guitar goal JSON.

        Output:
            str: JSON string.

        Edge Cases Considered:
            - Test stub only.
        """
        _ = s, u
        return json.dumps({"target_skill": "guitar", "desired_proficiency": "beginner"})

    goal, blk, clr, _ = await parse_learning_goal(
        "L1", goal_text, _enabled_config(), llm_caller=_llm
    )
    assert not blk and not clr
    assert goal.target_skill == "guitar"
