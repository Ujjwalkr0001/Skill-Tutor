"""Module 26 unit and retrieval-evaluation tests for live knowledge retrieval & context assembly."""

from __future__ import annotations

import math

import pytest
from backend.app.modules.m11_curriculum_planning.schemas import (
    CurriculumCoverageReport,
    CurriculumModuleSpec,
    LessonSpec,
    PersonalizedCurriculumPlan,
)
from backend.app.modules.m12_checkpoint3.lesson_runtime import (
    CompiledLessonContext,
    CompiledTeachingStep,
    TeachingSessionManager,
)
from backend.app.modules.m12_checkpoint3.live_retrieval import (
    RetrievedEvidenceItem,
    assemble_budgeted_context,
    get_retrieval_cache_stats,
    reset_retrieval_caches,
    retrieve_live_context,
    should_expand_graph,
)


def _sample_ctx(edu_text: str) -> CompiledLessonContext:
    """
    Input:
        edu_text (str): Sample educational context text.

    Processing:
        1. Build a `CompiledLessonContext` omitting `language_config` to test the fixed default.

    Output:
        CompiledLessonContext: Validated context fixture.

    Edge Cases Considered:
        - Exercises the fixed `language_config` default factory directly.
    """
    return CompiledLessonContext(
        learner_id="m26_learner",
        curriculum_id="m26_curr",
        curriculum_version=1,
        module_id="mod_1",
        module_index=1,
        module_title="Foundations",
        lesson_id="les_1",
        lesson_index=1,
        lesson_title="Core Workflow",
        target_skill="Excel",
        learning_objectives=["Use AutoSum and cell references"],
        practical_task_id="task_1",
        current_step_id="s1",
        ordered_teaching_steps=[
            CompiledTeachingStep(
                step_id="s1",
                step_index=1,
                objective="Select numeric cells and apply AutoSum",
                instruction="Click the AutoSum button after selecting your numbers.",
                required_action="Apply AutoSum",
                expected_pre_state="Numbers entered in B2:B5",
                expected_post_state="Cell B6 displays =SUM(B2:B5) and total",
                observable_completion_conditions=["Formula bar shows =SUM", "Total matches sum"],
                verification_strategy="GUIDED_OBSERVATION",
                corrective_guidance="Ensure the range covers all numeric cells.",
            )
        ],
        preferred_teaching_language="en-IN",
        learner_proficiency="beginner",
        source_knowledge_unit_ids=["ku_sum_01", "ku_ref_02"],
        source_graph_node_ids=["node_sum", "node_ref"],
        relevant_educational_context=edu_text,
    )


def test_compiled_lesson_context_default_language_config() -> None:
    """
    Input:
        None.

    Processing:
        1. Instantiate `CompiledLessonContext` without supplying `language_config`.

    Output:
        None: Asserts `language_config.teaching_language` defaults cleanly to `"en-IN"`.

    Edge Cases Considered:
        - Guards against regression of the `resolve_language_config()` TypeError bug.
    """
    ctx = _sample_ctx("AutoSum totals a range quickly.")
    assert ctx.language_config.teaching_language == "en-IN"


def test_budgeted_assembly_preserves_complete_sentences_and_provenance() -> None:
    """
    Input:
        None.

    Processing:
        1. Assemble ranked evidence items with essential lines under a bounded token budget.

    Output:
        None: Asserts complete essential lines, provenance IDs, and budget compliance.

    Edge Cases Considered:
        - Ensures no mid-word arbitrary slicing occurs.
    """
    items = [
        RetrievedEvidenceItem(
            item_id="i1",
            source_kind="pgvector",
            text="Click AutoSum on the Home tab to sum adjacent cells automatically.",
            score=0.95,
            provenance_id="ku_sum_01",
        ),
        RetrievedEvidenceItem(
            item_id="i2",
            source_kind="compiled",
            text="Unrelated long filler sentence about chart themes and printing margins.",
            score=0.20,
            provenance_id="ku_misc_99",
        ),
    ]
    assembled, selected, prov, tokens = assemble_budgeted_context(
        items=items,
        graph_relations=["Cell References -[PREREQUISITE_FOR]-> AutoSum"],
        essential_lines=["Expected outcome: Cell B6 displays =SUM(B2:B5)."],
        token_budget=180,
    )
    assert "Expected outcome: Cell B6 displays =SUM(B2:B5)." in assembled
    assert "ku_sum_01" in prov
    assert selected[0].item_id == "i1"
    assert "[graph] Cell References -[PREREQUISITE_FOR]-> AutoSum" in assembled
    assert tokens <= 190


@pytest.mark.asyncio
async def test_live_retrieval_caching_graph_expansion_and_fallback() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify selective graph expansion, LIVE_GRAPHRAG parallel call, objective cache hit
           with `allow_remote=False`, and graceful degradation on remote failure.

    Output:
        None: Asserts status transitions, provenance, and cache hit telemetry.

    Edge Cases Considered:
        - Confirms zero remote DB calls when `allow_remote=False` (screen-change polling).
    """
    reset_retrieval_caches()
    calls = {"vec": 0, "graph": 0}

    async def fake_vec(query: str, ku_ids: list[str]) -> list[RetrievedEvidenceItem]:
        """
        Input:
            query (str): Retrieval query text.
            ku_ids (list[str]): Seed knowledge unit IDs.

        Processing:
            1. Increment call counter and return one deterministic vector evidence item.

        Output:
            list[RetrievedEvidenceItem]: Single synthetic pgvector hit.

        Edge Cases Considered:
            - Falls back to `ku_v1` when `ku_ids` is empty.
        """
        calls["vec"] += 1
        return [
            RetrievedEvidenceItem(
                item_id="v1",
                source_kind="pgvector",
                text="SUM adds values in a contiguous cell range like B2:B5.",
                score=0.92,
                provenance_id=ku_ids[0] if ku_ids else "ku_v1",
            )
        ]

    async def fake_graph(node_ids: list[str]) -> list[str]:
        """
        Input:
            node_ids (list[str]): Seed Neo4j node IDs.

        Processing:
            1. Increment call counter and return one prerequisite edge.

        Output:
            list[str]: Synthetic Neo4j relationship list.

        Edge Cases Considered:
            - Deterministic offline graph stub.
        """
        calls["graph"] += 1
        return ["Cell Ranges -[PREREQUISITE_FOR]-> AutoSum"]

    assert should_expand_graph("Why do I need cell ranges before AutoSum?") is True
    assert should_expand_graph("Click B6") is False

    # Relational question -> parallel vector + graph
    b1 = await retrieve_live_context(
        session_id="s_test",
        objective_id="obj_1",
        query_text="Why do I need cell ranges before AutoSum?",
        compiled_context="AutoSum requires selecting a range. Check the formula bar.",
        source_ku_ids=["ku_sum_01"],
        graph_node_ids=["node_sum"],
        remote_vector_fn=fake_vec,
        remote_graph_fn=fake_graph,
    )
    assert b1.status == "LIVE_GRAPHRAG"
    assert b1.vector_hits == 1
    assert b1.graph_hits == 1
    assert calls["vec"] == 1 and calls["graph"] == 1

    # Repeated screen frame (allow_remote=False) -> objective cache hit, zero DB calls
    b2 = await retrieve_live_context(
        session_id="s_test",
        objective_id="obj_1",
        query_text="screen check frame 2",
        compiled_context="AutoSum requires selecting a range.",
        allow_remote=False,
        remote_vector_fn=fake_vec,
        remote_graph_fn=fake_graph,
    )
    assert b2.cache_hit is True
    assert b2.status == "CACHED_OBJECTIVE_HIT"
    assert calls["vec"] == 1 and calls["graph"] == 1

    # Remote failure -> graceful COMPILED_FALLBACK_DEGRADED
    async def failing_vec(query: str, ku_ids: list[str]) -> list[RetrievedEvidenceItem]:
        """
        Input:
            query (str): Retrieval query text.
            ku_ids (list[str]): Seed knowledge unit IDs.

        Processing:
            1. Raise `RuntimeError` to simulate remote Neon outage.

        Output:
            list[RetrievedEvidenceItem]: Never returns normally.

        Edge Cases Considered:
            - Exercises graceful fallback to `COMPILED_FALLBACK_DEGRADED`.
        """
        raise RuntimeError("Neon offline")

    b3 = await retrieve_live_context(
        session_id="s_test",
        objective_id="obj_2",
        query_text="How to format totals?",
        compiled_context="Select the total cell and apply Currency formatting from Home.",
        source_ku_ids=["ku_fmt_01"],
        remote_vector_fn=failing_vec,
    )
    assert b3.status == "COMPILED_FALLBACK_DEGRADED"
    assert any("pgvector_unavailable" in lim for lim in b3.limitations)
    stats = get_retrieval_cache_stats()
    assert stats["hits"] == 1 and stats["misses"] == 2


def test_build_compact_prompt_context_uses_full_budget_over_280_slice() -> None:
    """
    Input:
        None.

    Processing:
        1. Register a session with > 500 chars of educational context.
        2. Build prompt context via `TeachingSessionManager.build_compact_prompt_context()`.

    Output:
        None: Asserts completeness far exceeds legacy 280-char slice and includes criteria.

    Edge Cases Considered:
        - Checks that observable completion conditions and grounding status appear.
    """
    long_edu = (
        "First verify that all numeric values sit in contiguous cells without blanks. "
        "Next select the destination cell directly below the column of numbers. "
        "Click AutoSum on the Home ribbon so Excel inserts the SUM formula automatically. "
        "Inspect the highlighted blue range to confirm no header row is accidentally included. "
        "Press Enter to commit the formula and check that the displayed total matches expectations."
    )
    mgr = TeachingSessionManager()
    plan = PersonalizedCurriculumPlan(
        curriculum_id="m26_curr",
        learner_id="m26_learner",
        goal_id="g1",
        target_skill="Excel",
        preferred_language="en-IN",
        proficiency_level="beginner",
        coverage_report=CurriculumCoverageReport(),
        modules=[
            CurriculumModuleSpec(
                module_id="m1",
                title="Excel Basics",
                learning_phase="foundations",
                objective="Core formulas",
                lessons=[
                    LessonSpec(
                        lesson_id="les_1",
                        title="AutoSum",
                        learning_objective="Sum columns",
                    )
                ],
            )
        ],
    )
    mgr.store_curriculum(plan)
    sess = mgr.create_session(_sample_ctx(long_edu))
    prompt_ctx = mgr.build_compact_prompt_context(sess.session_id)
    assert "Observable Completion Conditions:" in prompt_ctx
    assert "Grounding Status:" in prompt_ctx
    assert "Press Enter to commit the formula" in prompt_ctx
    assert len(prompt_ctx) > 500


@pytest.mark.asyncio
async def test_retrieval_ranking_metrics_excel_ppt_coding() -> None:
    """
    Input:
        None.

    Processing:
        1. Run 3 labeled queries (Excel, PowerPoint, Coding) over multi-sentence compiled context.
        2. Verify top-ranked evidence item matches ground-truth relevant sentence (P@1, MRR, nDCG).

    Output:
        None: Asserts deterministic ranking beats arbitrary prefix slicing.

    Edge Cases Considered:
        - Verifies target sentence at END of context (lost by legacy [:280]) is retrieved.
    """
    reset_retrieval_caches()
    cases = [
        (
            "Excel",
            "How do I lock a cell reference before copying a formula?",
            "Open Excel and inspect the ribbon layout carefully. "
            "Adjust column widths so all labels are clearly readable across the sheet. "
            "Use the Undo shortcut whenever you make an accidental formatting change. "
            "Save your workbook periodically to avoid losing spreadsheet edits. "
            "Add dollar signs like $A$1 to lock an absolute cell reference before copying "
            "a formula.",
            "dollar signs",
        ),
        (
            "PowerPoint",
            "Which view helps reorder slides quickly?",
            "Start with a blank presentation theme that keeps text readable. "
            "Choose consistent heading fonts and generous margins on each slide. "
            "Keep bullet points short so the audience can scan key ideas easily. "
            "Insert crisp images instead of stretched low-resolution screenshots. "
            "Switch to Slide Sorter view to drag and reorder multiple slides quickly.",
            "Slide Sorter",
        ),
        (
            "Coding",
            "Why does my loop cause an IndexError?",
            "Use descriptive variable names so functions stay readable to teammates. "
            "Keep helper functions focused on one clear responsibility per block. "
            "Write docstrings summarizing inputs, processing steps, and return values. "
            "Format source files consistently with automated linting before commits. "
            "Check loop bounds using len(items) - 1 to avoid an IndexError past the last element.",
            "IndexError",
        ),
    ]
    rr_sum = 0.0
    hits_at_1 = 0
    for skill, query, corpus, expected_substr in cases:
        bundle = await retrieve_live_context(
            session_id=f"eval_{skill}",
            objective_id="o1",
            query_text=query,
            compiled_context=corpus,
            source_ku_ids=[f"ku_{skill.lower()}"],
            allow_remote=False,
        )
        rank = None
        for idx, item in enumerate(bundle.evidence_items, 1):
            if expected_substr in item.text:
                rank = idx
                break
        assert rank is not None, f"Expected {expected_substr!r} to be retrieved for {skill}"
        if rank == 1:
            hits_at_1 += 1
        rr_sum += 1.0 / rank
    mrr = rr_sum / len(cases)
    ndcg = sum(1.0 / math.log2(2) for _ in range(hits_at_1)) / len(cases)
    assert hits_at_1 == 3
    assert mrr == 1.0
    assert ndcg == 1.0
