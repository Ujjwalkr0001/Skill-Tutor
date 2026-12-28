# Module 26 Architecture Decisions

## ADR-26.1: Event-Driven Objective/Query Caching Instead of Per-Frame Retrieval
- **Decision:** Cache `RetrievedGroundingBundle` by both `(session_id, objective_id)` and `(session_id, objective_id, query_sig)`. Pass `allow_remote=False` on `/api/v1/demo/check-action`.
- **Rationale:** Screen-change polling must never hit Neon or Neo4j on every frame. Caching preserves low latency while refreshing immediately on new questions or objective transitions.

## ADR-26.2: Sentence-Safe, Token-Budgeted Assembly Over `[:280]` Slicing
- **Decision:** Split compiled evidence on complete sentence boundaries (`.!?।` / newline), score by relevance to `(active objective + utterance)`, and pack complete items up to `420` tokens with provenance tags (`[source_kind:provenance_id]`).
- **Rationale:** Legacy `[:280]` slicing dropped `68.7%` of educational context and cut instructions mid-sentence.

## ADR-26.3: Selective Neo4j Graph Expansion
- **Decision:** Trigger bounded 1-hop Cypher expansion (`LIMIT 6`, `2.5s` timeout, strict TLS) only when `should_expand_graph()` detects relational/prerequisite cues or `force_graph=True`.
- **Rationale:** Avoids unnecessary Neo4j round-trips on simple UI-lookup turns while enabling prerequisite explanations when needed.

## ADR-26.4: Shared Context Across Fresh and Prefetched Branches
- **Decision:** Assemble `shared_lesson_ctx` once in `/api/v1/demo/ask-live` before branching into `PREFETCH_HIT+105B` vs fresh Gemma+WinOCR.
- **Rationale:** Eliminates context skew between fast-path and fallback-path turns.
