"""Integration tests for Module 10 bounded execution, failures, budget, cache, and gaps."""

from __future__ import annotations

import json

from backend.app.modules.m10_resource_discovery.config import DiscoveryConfig
from backend.app.modules.m10_resource_discovery.providers.mock_provider import MockSearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    DiscoveryStatus,
    LearningGoal,
    ResourceAcquisitionMode,
)
from backend.app.modules.m10_resource_discovery.service import ResourceDiscoveryService


def _cfg(**overrides: object) -> DiscoveryConfig:
    """
    Input:
        overrides (object): Optional budget/retry overrides.

    Processing:
        1. Return enabled test-only `DiscoveryConfig`.

    Output:
        DiscoveryConfig: Enabled config for integration tests.

    Edge Cases Considered:
        - Never alters production default env flags.
    """
    data = {
        "learning_experience_compiler_enabled": True,
        "autonomous_resource_discovery_enabled": True,
        "max_queries": 4,
        "max_retries": 1,
        "request_timeout_seconds": 0.2,
        "max_provider_requests": 10,
        "cache_ttl_seconds": 3600,
    }
    data.update(overrides)
    return DiscoveryConfig(**data)  # type: ignore[arg-type]


async def test_autonomous_discovery_partial_failure_timeout_and_cache() -> None:
    """
    Input:
        One healthy `MockSearchProvider`, one failing provider, and one timing-out provider.

    Processing:
        1. Run `discover_resources()` for an unseen skill (`pottery`).
        2. Verify healthy results survive partial failure + timeout (`PARTIAL`).
        3. Re-run same goal and verify cache hits prevent extra provider requests.

    Output:
        None (asserts resilience and 24h TTL caching).

    Edge Cases Considered:
        - Healthy provider is never aborted by a sibling timeout or exception.
    """
    good = MockSearchProvider(
        name="good_mock",
        results=[
            {
                "title": "Beginner Pottery Basics",
                "url": "https://example.org/pottery-1",
                "description": "Hand-building clay guide",
                "resource_type": "web",
            },
            {
                "title": "Pottery Wheel Video",
                "url": "https://www.youtube.com/watch?v=pot123",
                "resource_type": "video",
                "provider_resource_id": "pot123",
            },
        ],
    )
    failing = MockSearchProvider(name="bad_mock", fail_with=RuntimeError("503 down"))
    slow = MockSearchProvider(name="slow_mock", delay_seconds=1.0)

    async def _llm(sys_p: str, usr_p: str) -> str:
        """
        Input:
            sys_p (str): System prompt distinguishing goal parsing vs. query planning.
            usr_p (str): Unused user prompt.

        Processing:
            1. Return deterministic JSON matching the requested planning stage.

        Output:
            str: JSON response string.

        Edge Cases Considered:
            - Test stub only; never used in live demo.
        """
        _ = sys_p
        if "search queries" in sys_p.lower():
            return json.dumps(
                [
                    {
                        "text": "beginner pottery hand building",
                        "intended_resource_type": "web",
                        "preferred_language": "en",
                        "search_purpose": "conceptual",
                        "target_competency": "hand_building",
                        "priority": 1,
                    }
                ]
            )
        return json.dumps(
            {
                "target_skill": "pottery",
                "target_competencies": ["hand_building"],
                "desired_proficiency": "beginner",
            }
        )

    svc = ResourceDiscoveryService(
        config=_cfg(),
        providers=[good, failing, slow],
        llm_caller=_llm,
    )
    res1 = await svc.discover_resources("learner_1", "I want to learn pottery")
    assert res1.acquisition_mode == ResourceAcquisitionMode.AUTONOMOUS_RESOURCE_DISCOVERY
    assert res1.discovery_status == DiscoveryStatus.PARTIAL
    assert len(res1.discovered_candidates) >= 1
    first_good_calls = good.call_count
    assert first_good_calls >= 1

    res2 = await svc.discover_resources("learner_1", "I want to learn pottery")
    assert good.call_count == first_good_calls  # Served from TTL cache!
    assert any(st.cache_hits > 0 for st in res2.provider_stats if st.provider_name == "good_mock")


async def test_user_provided_skips_search_and_supplementary_forces_hybrid() -> None:
    """
    Input:
        Learner with existing resource IDs, followed by a supplementary call from Module 11.

    Processing:
        1. Verify `discover_resources()` with IDs skips search (`USER_PROVIDED_RESOURCES`).
        2. Verify `discover_supplementary_resources()` runs `HYBRID_RESOURCE_DISCOVERY`,
           respects `excluded_resource_ids`, and respects `search_budget`.

    Output:
        None (asserts contract consumed by Modules 11/12).

    Edge Cases Considered:
        - Budget exhaustion halts extra provider calls cleanly.
    """
    prov = MockSearchProvider(
        name="sup_mock",
        results=[
            {"title": "Old Doc", "url": "https://example.org/old", "resource_type": "web"},
            {"title": "New Stitch Video", "url": "https://example.org/new", "resource_type": "web"},
        ],
    )
    svc = ResourceDiscoveryService(config=_cfg(max_provider_requests=2), providers=[prov])

    user_res = await svc.discover_resources(
        "learner_1", "learn embroidery", user_provided_resource_ids=["res_abc"]
    )
    assert user_res.acquisition_mode == ResourceAcquisitionMode.USER_PROVIDED_RESOURCES
    assert user_res.discovery_status == DiscoveryStatus.COMPLETED
    assert prov.call_count == 0

    goal = LearningGoal(learner_id="learner_1", raw_goal="embroidery", target_skill="embroidery")
    sup_res = await svc.discover_supplementary_resources(
        learning_goal=goal,
        missing_competencies=["french_knot"],
        missing_evidence_requirements=["close_up_video"],
        excluded_resource_ids=["https://example.org/old"],
        search_budget=1,
    )
    assert sup_res.acquisition_mode == ResourceAcquisitionMode.HYBRID_RESOURCE_DISCOVERY
    assert sup_res.provider_requests_used <= 1
    urls = [c.canonical_url for c in sup_res.discovered_candidates]
    assert "https://example.org/old" not in urls
