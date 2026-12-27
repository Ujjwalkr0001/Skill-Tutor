# Module 10 — Intelligent Learning Goal Understanding and Autonomous Resource Discovery

> **Status:** Implemented & Unit/Integration/Sarvam-Live Verified (`LEARNING_EXPERIENCE_COMPILER_ENABLED=false`, `AUTONOMOUS_RESOURCE_DISCOVERY_ENABLED=false` by default)
> **Live Search Providers (Tavily / YouTube):** **BLOCKED** (API keys not configured in `.env`; mock provider never used in live demo)
> **Architecture Graph:** [graph-10.dot](../graphs/graph-10.dot) | [graph-10.png](../graphs/graph-10.png)

## 1. Scope Implemented (`backend/app/modules/m10_resource_discovery/`)

- `config.py` — Disabled-by-default flags + configurable defaults (`max_queries=8`, `max_retries=2`, `request_timeout_seconds=10.0`, `max_provider_requests=30`, `cache_ttl_seconds=86400`).
- `schemas.py` — `LearningGoal` (with `learning_purpose`, `accessibility_requirements`, `explicit_requirements`), `ResourceAcquisitionMode`, `DiscoveryStatus` (`COMPLETED`, `PARTIAL`, `FAILED`, `NEEDS_CLARIFICATION`, `BLOCKED`), `SearchQuery`, `SearchPlan`, `ResourceCandidate`, `RejectedCandidate`, `ProviderRequestStats`, `ResourceDiscoveryResult`.
- `goal_parser.py` & `learner_context_adapter.py` — Unsafe-goal gate (`BLOCKED`), read-only M02 `LearnerContext` adapter, isolated Sarvam `sarvam-105b-conversations` structured parser, strict JSON validation, vague-goal clarification (`NEEDS_CLARIFICATION`).
- `acquisition_mode_router.py` — Strict rule: `HYBRID_RESOURCE_DISCOVERY` only when learner provides resources **and** asks for extra search, or a later module calls `discover_supplementary_resources()`.
- `search_planner.py` — Dynamic LLM query planner bounded to `max_queries=8` with deduplication and zero hardcoded skill-name mappings.
- `providers/` — `base.py` (`SearchProvider`), `tavily_provider.py`, `youtube_provider.py`, `local_resource_provider.py`, `mock_provider.py` (tests only, `is_mock=True`).
- `search_executor.py` — Bounded async concurrency (`Semaphore`), `10s` timeout, `2` retries, `24h` TTL cache, `30` provider-request cap, partial failure isolation.
- `resource_normalizer.py` & `resource_filter.py` — Canonical URL/provider-ID dedupe, unknown metadata preserved as `None`/unknown, SSRF/scheme/exclusion guards.
- `discovery_repository.py`, `service.py`, `router.py` — Learner-isolated persistence, `discover_resources()`, `discover_supplementary_resources(...)` for Modules 11/12, FastAPI routes under `/api/v1/m10/*`.

## 2. Output Contract for Module 11

`ResourceDiscoveryResult` contains `learning_goal`, `learner_context_ref`, `acquisition_mode`, `search_plan`, `user_provided_resource_ids`, `discovered_candidates`, `rejected_candidates`, `provider_stats`, `queries_executed`, `provider_requests_used`, `unresolved_information`, `discovery_status`, and `limitations`.
