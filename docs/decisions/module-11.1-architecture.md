# Module 11.1 — Architecture Decisions

1. **Additive Flag-Gated Upgrade:** All new behavior sits behind `SOURCE_GROUNDED_CURRICULUM_ENABLED=false` and `SEMANTIC_RESOURCE_RANKING_ENABLED=false` inside `m11_curriculum_planning/`. Zero edits to Modules 01–10.
2. **Metadata-Only Honesty:** YouTube discovery links are marked `METADATA_ONLY` rather than bypassed/downloaded, and `METADATA_ONLY` resources cannot satisfy `TEACHING_READY`, `REFERENCE_READY`, or `VERIFICATION_READY`.
3. **Degraded Graph Transparency:** When Neo4j is not queried during offline planning, `GroundedCurriculumContext` explicitly sets `graph_retrieval_status="DEGRADED_OFFLINE"` instead of fabricating nodes.
4. **No Background Gemma Requests:** `additional_background_gemma_calls = 0`.
