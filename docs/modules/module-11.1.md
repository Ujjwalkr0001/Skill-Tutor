# Module 11.1 — Source-Grounded Curriculum Refinement, Semantic Resource Intelligence and Content Acquisition

> **Status:** Implemented, Tested (`31/31`), & Live-Verified on 4 Skills
> **Default Flags:** `SOURCE_GROUNDED_CURRICULUM_ENABLED=false`, `SEMANTIC_RESOURCE_RANKING_ENABLED=false`
> **Audit:** [module-11.1-preimplementation-audit.md](../decisions/module-11.1-preimplementation-audit.md)
> **Architecture Graph:** [graph-11.1.dot](../graphs/graph-11.1.dot) | [graph-11.1.png](../graphs/graph-11.1.png)

## 1. Key Upgrades (`backend/app/modules/m11_curriculum_planning/`)

- `resources/semantic_resource_ranker.py` — Hybrid morphological stemming + synonym-root expansion + character 3-gram cosine similarity + review band (fixes `"conversation"` vs `"conversational"` regression).
- `resources/resource_acquisition_adapter.py` — Authorized SSRF-protected HTML/text fetching with bounded size/timeout; honestly marks YouTube URLs `METADATA_ONLY` (zero unauthorized downloads).
- `retrieval/curriculum_graphrag_adapter.py` — Deterministic SHA-256 chunking into `KnowledgeUnitSummary` records (`ku_*` IDs; refuses `METADATA_ONLY`) + explicit `DEGRADED_OFFLINE` reporting when Neo4j is not attached.
- `resources/evidence_classifier.py` — Explicit `EvidenceLevel` separating `DISCOVERY_METADATA` from `INGESTED_CONTENT`.
- `curriculum/hierarchical_curriculum_planner.py` — Prerequisite-depth-driven multi-phase grouping (`foundations`, `core_practice`, `applied_mastery`) without padding narrow goals.
- `curriculum/readiness_evaluator.py` — 5 independent readiness dimensions (`resource_discovery_status`, `content_ingestion_status`, `curriculum_planning_status`, `teaching_readiness_status`, `verification_preparation_status`); metadata-only can never satisfy `TEACHING_READY`.
- `service.py` — Wires full acquisition, chunking, supplementary round audit history (`supplementary_history`), and multi-phase grouping behind the disabled-by-default flags.

## 2. Output Contract for Module 12

Extended `PersonalizedCurriculumPlan` adds `acquired_resource_ids`, `metadata_only_resource_ids`, `ingested_artifact_ids`, `knowledge_unit_ids`, `supplementary_history`, `resource_discovery_status`, `content_ingestion_status`, `curriculum_planning_status`, `teaching_readiness_status`, and `verification_preparation_status` (compatibly preserving all M11 fields).
