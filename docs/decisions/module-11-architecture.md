# Module 11 — Architecture Decisions

1. **Additive Layer:** Consumes Module 10 `ResourceDiscoveryResult` directly and calls `discover_supplementary_resources(...)` for bounded gap filling; zero edits to Modules 01–10.
2. **Mandatory Gates Over Scores:** Commercial product/paywall URLs, duplicates, disallowed licenses, and blocked acquisitions fail eligibility regardless of relevance score.
3. **Deterministic Prerequisite Sequencing:** Uses `networkx.DiGraph` + `is_directed_acyclic_graph` + `topological_sort` so LLM outputs can never introduce invalid prerequisite cycles.
4. **Honest Mastery Separation:** Skips lessons only for `verified_mastery_ids`; self-reported `current_knowledge` adds a diagnostic check instead of skipping.
5. **No Background Gemma Calls:** Reuses `sarvam-105b-conversations` solely during offline curriculum compilation (`additional_background_gemma_calls = 0`).
