"""Orchestrator for Module 11 evaluation, competencies, coverage, and curriculum planning."""

from __future__ import annotations

from backend.app.modules.m10_resource_discovery.schemas import (
    DiscoveryStatus,
    ResourceCandidate,
    ResourceDiscoveryResult,
)
from backend.app.modules.m10_resource_discovery.service import ResourceDiscoveryService
from backend.app.modules.m11_curriculum_planning.competencies.competency_discovery import (
    LLMCaller,
    discover_competencies,
)
from backend.app.modules.m11_curriculum_planning.competencies.competency_resolver import (
    consolidate_competencies,
)
from backend.app.modules.m11_curriculum_planning.config import (
    CurriculumPlanningConfig,
    load_curriculum_planning_config,
)
from backend.app.modules.m11_curriculum_planning.coverage.coverage_analyzer import (
    analyze_curriculum_coverage,
)
from backend.app.modules.m11_curriculum_planning.curriculum.curriculum_planner import (
    build_personalized_curriculum,
)
from backend.app.modules.m11_curriculum_planning.curriculum.curriculum_repository import (
    CurriculumRepository,
)
from backend.app.modules.m11_curriculum_planning.curriculum.hierarchical_curriculum_planner import (
    group_lessons_hierarchically,
)
from backend.app.modules.m11_curriculum_planning.curriculum.prerequisite_validator import (
    validate_prerequisite_graph,
)
from backend.app.modules.m11_curriculum_planning.curriculum.readiness_evaluator import (
    evaluate_curriculum_readiness,
)
from backend.app.modules.m11_curriculum_planning.resources.evidence_classifier import (
    classify_instructional_evidence,
)
from backend.app.modules.m11_curriculum_planning.resources.resource_acquisition_adapter import (
    acquire_authorized_content,
)
from backend.app.modules.m11_curriculum_planning.resources.resource_evaluator import (
    evaluate_resource_quality,
)
from backend.app.modules.m11_curriculum_planning.retrieval.curriculum_graphrag_adapter import (
    KnowledgeUnitSummary,
    build_grounded_curriculum_context,
    chunk_acquired_content_to_knowledge_units,
)
from backend.app.modules.m11_curriculum_planning.schemas import (
    AcquisitionState,
    PersonalizedCurriculumPlan,
    ResourceEvaluationResult,
    SupplementaryRoundRecord,
)


class CurriculumPlanningService:
    """Source-grounded curriculum planner consuming Module 10 ResourceDiscoveryResult."""

    def __init__(
        self,
        config: CurriculumPlanningConfig | None = None,
        discovery_service: ResourceDiscoveryService | None = None,
        repository: CurriculumRepository | None = None,
        llm_caller: LLMCaller | None = None,
    ) -> None:
        """
        Input:
            config (CurriculumPlanningConfig | None): Optional settings override.
            discovery_service (ResourceDiscoveryService | None): Optional M10 service for
                bounded supplementary discovery calls.
            repository (CurriculumRepository | None): Optional learner-scoped repository.
            llm_caller (LLMCaller | None): Optional injected LLM caller for tests.

        Processing:
            1. Store config, optional M10 discovery adapter, repository, and LLM caller.

        Output:
            None.

        Edge Cases Considered:
            - Zero additional background Gemma requests.
        """
        self.config = config or load_curriculum_planning_config()
        self.discovery_service = discovery_service
        self.repository = repository or CurriculumRepository()
        self._llm_caller = llm_caller

    async def build_curriculum_plan(
        self,
        discovery_result: ResourceDiscoveryResult,
        curriculum_version: int = 1,
        resource_collection_version: int = 1,
    ) -> PersonalizedCurriculumPlan:
        """
        Input:
            discovery_result (ResourceDiscoveryResult): Validated output from Module 10.
            curriculum_version (int): Explicit curriculum version tag.
            resource_collection_version (int): Explicit resource collection version tag.

        Processing:
            1. Evaluate all discovered candidates across 6 independent dimensions plus
               mandatory licensing/commercial/duplicate gates.
            2. Classify instructional evidence preserving source provenance.
            3. Discover and consolidate competencies via LLM + deterministic resolver.
            4. Analyze coverage separating explanation vs. demonstration vs. assessment.
            5. Run bounded supplementary discovery via M10 when essential gaps exist and
               a discovery service is attached (stops immediately on exhaustion/no new hits).
            6. Validate prerequisite DAG deterministically with NetworkX topological sort.
            7. Build personalized `Module -> Lesson -> Practical Task -> Step` roadmap.
            8. Persist and return `PersonalizedCurriculumPlan` (consumed by Module 12).

        Output:
            PersonalizedCurriculumPlan: Grounded curriculum with honest readiness & limitations.

        Edge Cases Considered:
            - Does not fabricate reference extraction, numerical losses, or mastery scores.
            - Reports `PARTIALLY_VERIFIABLE` / `REQUIRES_ADDITIONAL_EVIDENCE` when demos
              or assessments are missing.
        """
        goal = discovery_result.learning_goal
        limitations: list[str] = list(discovery_result.limitations)
        seen_urls: set[str] = set()
        candidates: list[ResourceCandidate] = list(discovery_result.discovered_candidates)

        evaluations: list[ResourceEvaluationResult] = [
            evaluate_resource_quality(c, goal, self.config, seen_urls) for c in candidates
        ]
        # Wire ACTUAL Sarvam embeddinggemma-2 primary semantic ranking when enabled!
        if self.config.sarvam_embeddings_enabled and candidates:
            from backend.app.modules.m11_curriculum_planning.resources import (
                semantic_resource_ranker as _srr,
            )

            sarvam_scores, rank_status, rank_lims = await _srr.rank_candidates_with_sarvam(
                candidates, goal, self.config
            )
            limitations.extend(rank_lims)
            for ev in evaluations:
                brk = sarvam_scores.get(ev.candidate_id)
                if brk is not None:
                    ev.ranking_breakdown = brk
                    ev.relevance_score = brk.combined_score
                    ev.evaluation_reasons.extend(brk.reasons)
            evaluations.sort(key=lambda e: e.relevance_score, reverse=True)
            _ = rank_status
        eligible_ids = {ev.candidate_id for ev in evaluations if ev.eligible}
        eligible_cands = [c for c in candidates if c.candidate_id in eligible_ids]
        ev_by_id = {ev.candidate_id: ev for ev in evaluations}

        acquired_ids: list[str] = []
        metadata_only_ids: list[str] = []
        artifact_ids: list[str] = []
        knowledge_units: list[KnowledgeUnitSummary] = []

        if self.config.source_grounded_curriculum_enabled:
            for cand in eligible_cands:
                acq_state, art_id, text, acq_lims = await acquire_authorized_content(
                    cand, self.config
                )
                ev_by_id[cand.candidate_id].acquisition_state = acq_state
                limitations.extend(acq_lims)
                if acq_state == AcquisitionState.ACQUIRED and art_id and text:
                    cand.metadata["ingested_content"] = text
                    cand.metadata["artifact_id"] = art_id
                    acquired_ids.append(cand.candidate_id)
                    artifact_ids.append(art_id)
                    knowledge_units.extend(
                        chunk_acquired_content_to_knowledge_units(
                            cand.candidate_id,
                            cand.canonical_url,
                            art_id,
                            text,
                            acq_state,
                        )
                    )
                else:
                    metadata_only_ids.append(cand.candidate_id)
            ctx = build_grounded_curriculum_context(knowledge_units, neo4j_available=False)
            limitations.extend(ctx.limitations)
        else:
            metadata_only_ids = [c.candidate_id for c in eligible_cands]

        evidence_items = classify_instructional_evidence(eligible_cands, evaluations)
        raw_comps, comp_lims = await discover_competencies(
            goal=goal,
            eligible_candidates=eligible_cands,
            config=self.config,
            llm_caller=self._llm_caller,
        )
        limitations.extend(comp_lims)
        competencies = consolidate_competencies(raw_comps)
        coverage = analyze_curriculum_coverage(competencies, evidence_items)

        rounds_run = 0
        sup_history: list[SupplementaryRoundRecord] = []
        while (
            self.discovery_service is not None
            and rounds_run < self.config.max_supplementary_rounds
            and (
                coverage.missing_competencies
                or coverage.missing_demonstrations
                or coverage.missing_assessments
            )
        ):
            rounds_run += 1
            missing_before = sorted(
                set(
                    coverage.missing_competencies
                    + coverage.missing_demonstrations
                    + coverage.missing_assessments
                )
            )
            missing_reqs = sorted(
                set(
                    (["practical_demonstration"] if coverage.missing_demonstrations else [])
                    + (["assessment_example"] if coverage.missing_assessments else [])
                )
            )
            sup_res = await self.discovery_service.discover_supplementary_resources(
                learning_goal=goal,
                missing_competencies=missing_before,
                missing_evidence_requirements=missing_reqs,
                excluded_resource_ids=list(seen_urls),
                search_budget=self.config.supplementary_search_budget,
            )
            if sup_res.discovery_status == DiscoveryStatus.BLOCKED:
                limitations.append("Supplementary discovery blocked by feature flags.")
                sup_history.append(
                    SupplementaryRoundRecord(
                        round_number=rounds_run,
                        missing_before=missing_before,
                        remaining_gaps=missing_before,
                        termination_reason="feature_flags_blocked",
                    )
                )
                break
            new_cands = [
                c for c in sup_res.discovered_candidates if c.canonical_url not in seen_urls
            ]
            if not new_cands:
                limitations.append("Supplementary discovery yielded no new unique resources.")
                sup_history.append(
                    SupplementaryRoundRecord(
                        round_number=rounds_run,
                        missing_before=missing_before,
                        remaining_gaps=missing_before,
                        termination_reason="no_new_unique_resources",
                    )
                )
                break
            acq_in_round = 0
            for c in new_cands:
                ev = evaluate_resource_quality(c, goal, self.config, seen_urls)
                candidates.append(c)
                evaluations.append(ev)
                ev_by_id[c.candidate_id] = ev
                if ev.eligible:
                    eligible_cands.append(c)
                    if self.config.source_grounded_curriculum_enabled:
                        acq_s, a_id, txt, a_lims = await acquire_authorized_content(c, self.config)
                        ev.acquisition_state = acq_s
                        limitations.extend(a_lims)
                        if acq_s == AcquisitionState.ACQUIRED and a_id and txt:
                            c.metadata["ingested_content"] = txt
                            c.metadata["artifact_id"] = a_id
                            acquired_ids.append(c.candidate_id)
                            artifact_ids.append(a_id)
                            acq_in_round += 1
                            knowledge_units.extend(
                                chunk_acquired_content_to_knowledge_units(
                                    c.candidate_id, c.canonical_url, a_id, txt, acq_s
                                )
                            )
                        else:
                            metadata_only_ids.append(c.candidate_id)
                    else:
                        metadata_only_ids.append(c.candidate_id)
            evidence_items = classify_instructional_evidence(eligible_cands, evaluations)
            new_elig_ids = [
                c.candidate_id for c in new_cands if ev_by_id[c.candidate_id].eligible
            ]
            for comp in competencies:
                if (
                    comp.competency_id in coverage.missing_competencies
                    or comp.competency_id in coverage.missing_demonstrations
                    or comp.competency_id in coverage.missing_assessments
                ):
                    for nid in new_elig_ids:
                        if nid not in comp.source_candidate_ids:
                            comp.source_candidate_ids.append(nid)
            coverage = analyze_curriculum_coverage(competencies, evidence_items)
            rem = sorted(
                set(
                    coverage.missing_competencies
                    + coverage.missing_demonstrations
                    + coverage.missing_assessments
                )
            )
            sup_history.append(
                SupplementaryRoundRecord(
                    round_number=rounds_run,
                    missing_before=missing_before,
                    newly_discovered_count=len(new_cands),
                    acquired_count=acq_in_round,
                    ingested_count=acq_in_round,
                    remaining_gaps=rem,
                    termination_reason="completed_round",
                )
            )

        ordered_ids, dag_errors = validate_prerequisite_graph(competencies)
        modules, decisions = build_personalized_curriculum(
            goal=goal,
            competencies=competencies,
            ordered_ids=ordered_ids,
            eligible_candidates=eligible_cands,
            coverage=coverage,
        )
        if self.config.source_grounded_curriculum_enabled:
            lesson_map = {
                les.target_competency_ids[0]: les
                for mod in modules
                for les in mod.lessons
                if les.target_competency_ids
            }
            modules = group_lessons_hierarchically(
                target_skill=goal.target_skill or goal.raw_goal,
                competencies=competencies,
                ordered_ids=ordered_ids,
                lessons_by_comp=lesson_map,
            )

        missing_ev_reqs: list[str] = []
        if coverage.missing_demonstrations:
            missing_demos = ", ".join(coverage.missing_demonstrations)
            missing_ev_reqs.append(f"Missing practical demonstrations for: {missing_demos}")
        if coverage.missing_assessments:
            missing_ev_reqs.append(
                f"Missing assessment evidence for: {', '.join(coverage.missing_assessments)}"
            )

        if self.config.source_grounded_curriculum_enabled:
            readiness_dims = evaluate_curriculum_readiness(
                evaluations=evaluations,
                evidence_items=evidence_items,
                coverage=coverage,
                modules=modules,
                dag_errors=dag_errors,
            )
        else:
            legacy_readiness = (
                "REQUIRES_REVIEW"
                if dag_errors
                else (
                    "REQUIRES_ADDITIONAL_EVIDENCE"
                    if coverage.missing_competencies
                    else (
                        "PARTIALLY_VERIFIABLE"
                        if (coverage.partially_covered_competencies or coverage.missing_assessments)
                        else "TEACHING_READY"
                    )
                )
            )
            readiness_dims = {
                "resource_discovery_status": "DISCOVERY_COMPLETE"
                if evaluations
                else "DISCOVERY_PENDING",
                "content_ingestion_status": "METADATA_ONLY",
                "curriculum_planning_status": "REQUIRES_REVIEW"
                if dag_errors
                else "CURRICULUM_READY",
                "teaching_readiness_status": legacy_readiness,
                "verification_preparation_status": "NOT_STARTED",
                "readiness_status": legacy_readiness,
            }

        plan = PersonalizedCurriculumPlan(
            curriculum_version=curriculum_version,
            resource_collection_version=resource_collection_version,
            goal_id=goal.goal_id,
            learner_id=goal.learner_id,
            target_skill=goal.target_skill or goal.raw_goal,
            selected_resource_ids=[c.candidate_id for c in eligible_cands],
            acquired_resource_ids=acquired_ids,
            metadata_only_resource_ids=metadata_only_ids,
            ingested_artifact_ids=artifact_ids,
            knowledge_unit_ids=[ku.knowledge_unit_id for ku in knowledge_units],
            resource_evaluations=evaluations,
            evidence_items=evidence_items,
            competencies=competencies,
            ordered_competency_ids=ordered_ids,
            modules=modules,
            coverage_report=coverage,
            missing_evidence_requirements=missing_ev_reqs,
            supplementary_history=sup_history,
            personalization_decisions=decisions,
            source_evidence_ids=[ev.evidence_id for ev in evidence_items],
            supplementary_rounds_run=rounds_run,
            readiness_status=readiness_dims["readiness_status"],
            resource_discovery_status=readiness_dims["resource_discovery_status"],
            content_ingestion_status=readiness_dims["content_ingestion_status"],
            curriculum_planning_status=readiness_dims["curriculum_planning_status"],
            teaching_readiness_status=readiness_dims["teaching_readiness_status"],
            verification_preparation_status=readiness_dims["verification_preparation_status"],
            validation_errors=dag_errors,
            limitations=limitations,
        )
        self.repository.save(plan)
        # Wire ACTUAL Neon pgvector, Neo4j bounded expansion & durable JSONB persistence!
        if (
            self.config.durable_curriculum_persistence_enabled
            or self.config.source_grounded_graphrag_enabled
        ):
            import os

            from backend.app.modules.m11_3_semantic_persistence.config import (
                load_module_11_3_config,
            )

            m113_cfg = load_module_11_3_config()
            if self.config.source_grounded_graphrag_enabled and m113_cfg.neo4j_uri:
                from backend.app.modules.m11_3_semantic_persistence.semantic_graph_expander import (
                    expand_procedural_graph_bounded,
                    upsert_procedural_edge,
                )

                for idx, comp in enumerate(competencies):
                    res_id = (
                        comp.source_candidate_ids[0]
                        if comp.source_candidate_ids
                        else plan.curriculum_id
                    )
                    try:
                        upsert_procedural_edge(
                            m113_cfg,
                            learner_id=goal.learner_id,
                            resource_id=res_id,
                            resource_version=resource_collection_version,
                            source_name=plan.target_skill,
                            rel_type="SUPPORTED_BY",
                            target_name=comp.competency_id,
                        )
                        if not comp.prerequisite_ids and idx > 0:
                            upsert_procedural_edge(
                                m113_cfg,
                                learner_id=goal.learner_id,
                                resource_id=res_id,
                                resource_version=resource_collection_version,
                                source_name=competencies[idx - 1].competency_id,
                                rel_type="PREREQUISITE_OF",
                                target_name=comp.competency_id,
                            )
                        for pid in comp.prerequisite_ids:
                            upsert_procedural_edge(
                                m113_cfg,
                                learner_id=goal.learner_id,
                                resource_id=res_id,
                                resource_version=resource_collection_version,
                                source_name=pid,
                                rel_type="PREREQUISITE_OF",
                                target_name=comp.competency_id,
                            )
                    except Exception as exc:
                        limitations.append(f"Neo4j edge upsert skipped ({exc}).")
                g_res = expand_procedural_graph_bounded(
                    m113_cfg,
                    [goal.target_skill] + [c.competency_id for c in competencies[:3]],
                    goal.learner_id,
                )
                limitations.extend(g_res.limitations)
            if self.config.durable_curriculum_persistence_enabled:
                dsn = os.getenv("POSTGRES_DSN", "").strip()
                if dsn:
                    from backend.app.modules.m11_3_semantic_persistence.durable_store import (
                        NeonCurriculumStore,
                    )

                    store = NeonCurriculumStore(dsn)
                    try:
                        await store.ensure_schema()
                        await store.upsert_curriculum_plan(
                            curriculum_id=plan.curriculum_id,
                            learner_id=plan.learner_id,
                            curriculum_version=plan.curriculum_version,
                            target_skill=plan.target_skill,
                            payload=plan.model_dump(mode="json"),
                        )
                        if self.config.sarvam_embeddings_enabled and knowledge_units:
                            from backend.app.core.config import get_settings
                            from backend.app.providers.interfaces.models import EmbeddingRequest
                            from backend.app.providers.sarvam.embeddings import (
                                SarvamEmbeddingProvider,
                            )

                            emb_p = SarvamEmbeddingProvider(get_settings())
                            ku_batch = knowledge_units[:6]
                            e_resp = await emb_p.embed(
                                EmbeddingRequest(texts=[k.excerpt for k in ku_batch])
                            )
                            for ku, vec in zip(ku_batch, e_resp.embeddings, strict=True):
                                await store.upsert_pgvector(
                                    vector_id=f"vec_{ku.knowledge_unit_id}",
                                    learner_id=plan.learner_id,
                                    resource_id=ku.candidate_id,
                                    provider="sarvam",
                                    model_name="embeddinggemma-2",
                                    content_text=ku.excerpt,
                                    embedding=vec,
                                    resource_version=resource_collection_version,
                                    knowledge_unit_id=ku.knowledge_unit_id,
                                    artifact_id=ku.artifact_id,
                                )
                    except Exception as exc:
                        limitations.append(f"Durable Neon persistence skipped ({exc}).")
        return plan
