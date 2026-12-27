# Module 10 — Architecture Decisions

1. **Superseding Scope:** Implements *Intelligent Learning Goal Understanding and Autonomous Resource Discovery* only (`m10_resource_discovery/`). Curriculum generation, reference extraction, math verification, and real-time teaching remain untouched.
2. **Default Safety Flags:** Both `LEARNING_EXPERIENCE_COMPILER_ENABLED` and `AUTONOMOUS_RESOURCE_DISCOVERY_ENABLED` default to `false`; discovery refuses to run with `DiscoveryStatus.BLOCKED` while off.
3. **Strict HYBRID Rule:** `HYBRID_RESOURCE_DISCOVERY` triggers only when the learner provides resources **and** sets `request_extra_search=True`, or when Modules 11/12 call `discover_supplementary_resources()`.
4. **Honest Live Demo Policy:** `MockSearchProvider` is flagged `is_mock=True` and is never registered automatically in live mode. Missing `TAVILY_API_KEY` / `YOUTUBE_API_KEY` are reported explicitly as unconfigured/`blocked`.
5. **Protected Baseline:** Zero edits to Modules 01–09 (handwriting, camera, digital tutor, `Gemma 4`, `WinOCR`, `box_snapper`, `Saaras v4`, `Bulbul v4 Flash WS`, Electron overlays, Neon PG/`PgVectorStore`/Neo4j). Additional background Gemma requests: **`0`**.
