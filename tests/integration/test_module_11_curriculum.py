"""Integration tests for Module 10 -> Module 11 handoff, supplementary discovery, and mastery."""

from __future__ import annotations

import json

from backend.app.modules.m10_resource_discovery.config import DiscoveryConfig
from backend.app.modules.m10_resource_discovery.providers.mock_provider import MockSearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    DiscoveryStatus,
    LearningGoal,
    ResourceAcquisitionMode,
    ResourceCandidate,
    ResourceDiscoveryResult,
    SearchResourceType,
)
from backend.app.modules.m10_resource_discovery.service import ResourceDiscoveryService
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.service import CurriculumPlanningService


async def test_module_10_to_11_pipeline_supplementary_and_personalization() -> None:
    """
    Input:
        A Module 10 `ResourceDiscoveryResult` with explanation-only resource plus a mock
        supplementary discovery provider returning a video demonstration + quiz resource.

    Processing:
        1. Build personalized curriculum for an experienced learner with 1 verified mastery ID.
        2. Verify bounded supplementary discovery fires automatically once for missing gaps.
        3. Verify verified competency is skipped and self-reported familiarity gets diagnostic.
        4. Verify cross-learner read isolation returns `None`.

    Output:
        None (asserts end-to-end Module 10 -> Module 11 contract).

    Edge Cases Considered:
        - Never skips lessons based solely on self-reported familiarity.
    """
    goal = LearningGoal(
        learner_id="L1",
        raw_goal="learn origami paper folding",
        target_skill="origami paper folding",
        target_competencies=["valley fold", "mountain fold"],
        current_knowledge=["mountain fold"],
        verified_mastery_ids=["valley_fold"],
        available_minutes_per_day=25,
    )
    disc = ResourceDiscoveryResult(
        learning_goal=goal,
        acquisition_mode=ResourceAcquisitionMode.AUTONOMOUS_RESOURCE_DISCOVERY,
        discovered_candidates=[
            ResourceCandidate(
                candidate_id="c_init",
                title="Origami Concepts Guide",
                canonical_url="https://example.org/origami-guide",
                provider="tavily",
                resource_type=SearchResourceType.WEB,
                discovery_query_id="q1",
            )
        ],
        discovery_status=DiscoveryStatus.COMPLETED,
    )

    sup_prov = MockSearchProvider(
        name="sup_mock",
        results=[
            {
                "title": "Origami Step by Step Tutorial Practice Exercise",
                "url": "https://www.youtube.com/watch?v=ori999",
                "description": "Beginner tutorial with practice exercise quiz",
                "resource_type": "video",
                "provider_resource_id": "ori999",
            }
        ],
    )
    m10 = ResourceDiscoveryService(
        config=DiscoveryConfig(
            learning_experience_compiler_enabled=True,
            autonomous_resource_discovery_enabled=True,
        ),
        providers=[sup_prov],
    )

    async def _comp_llm(sys_p: str, usr_p: str) -> str:
        """
        Input:
            sys_p (str): Unused system prompt.
            usr_p (str): Unused user prompt.

        Processing:
            1. Return deterministic ordered origami competencies.

        Output:
            str: JSON array string.

        Edge Cases Considered:
            - Test stub only.
        """
        _ = sys_p, usr_p
        return json.dumps(
            [
                {
                    "competency_id": "valley_fold",
                    "name": "Valley Fold",
                    "description": "Fold paper inward cleanly.",
                    "difficulty_level": "beginner",
                    "prerequisite_ids": [],
                    "source_candidate_ids": ["c_init"],
                },
                {
                    "competency_id": "mountain_fold",
                    "name": "Mountain Fold",
                    "description": "Fold paper outward cleanly.",
                    "difficulty_level": "beginner",
                    "prerequisite_ids": ["valley_fold"],
                    "source_candidate_ids": ["c_init"],
                },
            ]
        )

    m11 = CurriculumPlanningService(
        config=CurriculumPlanningConfig(max_supplementary_rounds=1),
        discovery_service=m10,
        llm_caller=_comp_llm,
    )
    plan = await m11.build_curriculum_plan(disc, curriculum_version=1)
    assert plan.supplementary_rounds_run == 1
    assert plan.ordered_competency_ids == ["valley_fold", "mountain_fold"]
    lessons = [les for m in plan.modules for les in m.lessons]
    assert len(lessons) == 2
    assert lessons[0].skipped_due_to_verified_mastery is True
    assert lessons[1].needs_diagnostic_check is True
    assert m11.repository.get_for_learner(plan.curriculum_id, "L1") is not None
    assert m11.repository.get_for_learner(plan.curriculum_id, "OTHER") is None
