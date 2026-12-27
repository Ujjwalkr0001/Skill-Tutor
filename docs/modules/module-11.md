# Module 11 — Intelligent Resource Evaluation, Competency Discovery and Adaptive Curriculum Planning

> **Status:** Implemented, Tested & Live-Verified (`M10 -> M11` with real Sarvam, Tavily, YouTube)
> **Scope Boundary:** No reference artifact extraction, no numerical loss functions, no real-time verification (deferred to Modules 12/13).
> **Architecture Graph:** [graph-11.dot](../graphs/graph-11.dot) | [graph-11.png](../graphs/graph-11.png)

## 1. Components (`backend/app/modules/m11_curriculum_planning/`)

- `config.py` — Bounded supplementary limits (`max_supplementary_rounds=2`, `supplementary_search_budget=6`) and Sarvam text LLM config.
- `schemas.py` — `ResourceEvaluationResult`, `ClassifiedEvidenceItem`, `DiscoveredCompetency`, `CurriculumCoverageReport`, `PracticalTaskSpec`, `LessonSpec`, `CurriculumModuleSpec`, `PersonalizedCurriculumPlan`.
- `resources/resource_evaluator.py` — 6 independent uncalibrated score dimensions (`relevance_score`, `source_reliability_score`, `learner_suitability_score`, `teaching_coverage_score`, `verification_evidence_score`, `acquisition_feasibility_score`) + mandatory failure gates (commercial `/products/` pages, duplicates, licensing, acquisition).
- `resources/evidence_classifier.py` — Classifies instructional roles preserving provenance and snippet-only limitations.
- `competencies/competency_discovery.py` — Sarvam LLM structured extraction (read-only reuse of M10 `call_sarvam_text_llm`).
- `competencies/competency_resolver.py` — Consolidates equivalent competencies while preserving distinct difficulty levels & contradictions.
- `coverage/coverage_analyzer.py` — Separates conceptual explanation, practical demonstration, and assessment evidence (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `MISSING_EVIDENCE`, `CONFLICTING_EVIDENCE`).
- `curriculum/prerequisite_validator.py` — Deterministic NetworkX DAG validation and topological sort.
- `curriculum/curriculum_planner.py` — Builds `Module -> Lesson -> Practical Task -> Step` plans; skips **only** verified mastery and flags self-reported familiarity for diagnostic checks.
- `curriculum/curriculum_repository.py`, `service.py`, `router.py` — Learner-isolated persistence and FastAPI endpoints under `/api/v1/m11/*`: `GET /status`, `POST /plan`, `GET /plans/{curriculum_id}`.

## 2. Output Contract for Module 12

`PersonalizedCurriculumPlan` provides `curriculum_id`, version tags (`curriculum_version`, `resource_collection_version`, `competency_graph_version`, `learner_path_version`), `selected_resource_ids`, `resource_evaluations`, `evidence_items`, `competencies`, `ordered_competency_ids`, `modules`, `coverage_report`, `missing_evidence_requirements`, `personalization_decisions`, `readiness_status`, and `limitations`.
