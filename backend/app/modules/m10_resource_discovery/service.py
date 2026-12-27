"""Orchestrator for Module 10 Learning Goal Understanding & Autonomous Resource Discovery."""

from __future__ import annotations

from typing import Any

from backend.app.modules.m10_resource_discovery.acquisition_mode_router import (
    resolve_resource_acquisition_mode,
)
from backend.app.modules.m10_resource_discovery.config import (
    DiscoveryConfig,
    load_discovery_config,
)
from backend.app.modules.m10_resource_discovery.discovery_repository import DiscoveryRepository
from backend.app.modules.m10_resource_discovery.goal_parser import (
    LLMTextCaller,
    parse_learning_goal,
)
from backend.app.modules.m10_resource_discovery.providers.base import SearchProvider
from backend.app.modules.m10_resource_discovery.providers.local_resource_provider import (
    LocalResourceSearchProvider,
)
from backend.app.modules.m10_resource_discovery.providers.tavily_provider import (
    TavilySearchProvider,
)
from backend.app.modules.m10_resource_discovery.providers.youtube_provider import (
    YouTubeSearchProvider,
)
from backend.app.modules.m10_resource_discovery.resource_filter import filter_resource_candidates
from backend.app.modules.m10_resource_discovery.resource_normalizer import (
    deduplicate_resource_candidates,
    normalize_search_results,
)
from backend.app.modules.m10_resource_discovery.schemas import (
    DiscoveryStatus,
    LearningGoal,
    RejectedCandidate,
    ResourceAcquisitionMode,
    ResourceDiscoveryResult,
)
from backend.app.modules.m10_resource_discovery.search_executor import SearchExecutor
from backend.app.modules.m10_resource_discovery.search_planner import generate_search_plan


class ResourceDiscoveryService:
    """Bounded, flag-gated goal understanding and resource discovery service."""

    def __init__(
        self,
        config: DiscoveryConfig | None = None,
        providers: list[SearchProvider] | None = None,
        repository: DiscoveryRepository | None = None,
        llm_caller: LLMTextCaller | None = None,
    ) -> None:
        """
        Input:
            config (DiscoveryConfig | None): Optional config override (defaults to env).
            providers (list[SearchProvider] | None): Optional injected providers (for tests).
            repository (DiscoveryRepository | None): Optional learner-scoped repository.
            llm_caller (LLMTextCaller | None): Optional injected LLM caller (for tests).

        Processing:
            1. Load config (both compiler and discovery flags default to `false`).
            2. Register real providers (Tavily, YouTube, Local) when none are injected.
            3. Initialize `SearchExecutor` and `DiscoveryRepository`.

        Output:
            None.

        Edge Cases Considered:
            - Never registers `MockSearchProvider` automatically in live environments.
        """
        self.config = config or load_discovery_config()
        self.providers: list[SearchProvider] = (
            list(providers)
            if providers is not None
            else [
                TavilySearchProvider(
                    api_key=self.config.tavily_api_key,
                    timeout_seconds=self.config.request_timeout_seconds,
                ),
                YouTubeSearchProvider(
                    api_key=self.config.youtube_api_key,
                    timeout_seconds=self.config.request_timeout_seconds,
                ),
                LocalResourceSearchProvider(),
            ]
        )
        self.repository = repository or DiscoveryRepository()
        self.executor = SearchExecutor(self.config)
        self._llm_caller = llm_caller

    def _flags_enabled(self) -> bool:
        """
        Input:
            None.

        Processing:
            1. Check both `LEARNING_EXPERIENCE_COMPILER_ENABLED` and
               `AUTONOMOUS_RESOURCE_DISCOVERY_ENABLED`.

        Output:
            bool: True only when both flags are explicitly enabled.

        Edge Cases Considered:
            - Disabled flags strictly block discovery execution.
        """
        return (
            self.config.learning_experience_compiler_enabled
            and self.config.autonomous_resource_discovery_enabled
        )

    async def discover_resources(
        self,
        learner_id: str,
        raw_goal: str,
        user_provided_resource_ids: list[str] | None = None,
        request_extra_search: bool = False,
        learner_context: dict[str, Any] | None = None,
        excluded_resource_ids: list[str] | None = None,
    ) -> ResourceDiscoveryResult:
        """
        Input:
            learner_id (str): Authenticated learner ID.
            raw_goal (str): Natural-language learning goal.
            user_provided_resource_ids (list[str] | None): Existing user-supplied resources.
            request_extra_search (bool): Explicit learner opt-in for extra search (enables HYBRID).
            learner_context (dict[str, Any] | None): Optional Module 02 learner context dict.
            excluded_resource_ids (list[str] | None): IDs/URLs to skip during filtering.

        Processing:
            1. Refuse cleanly with `BLOCKED` if feature flags are disabled.
            2. Parse goal via `parse_learning_goal()` (handles unsafe -> `BLOCKED`,
               vague -> `NEEDS_CLARIFICATION`).
            3. Route acquisition mode (`USER_PROVIDED`, `AUTONOMOUS`, or `HYBRID`).
            4. For `USER_PROVIDED_RESOURCES`, skip external search and return `COMPLETED`.
            5. Generate and validate bounded search plan.
            6. Execute concurrent searches within retry/timeout/budget limits.
            7. Normalize, deduplicate, and safety-filter candidates.
            8. Resolve honest terminal status (`COMPLETED`, `PARTIAL`, or `FAILED`) and persist.

        Output:
            ResourceDiscoveryResult: Contract consumed by Module 11.

        Edge Cases Considered:
            - Never runs discovery when feature flags are off.
            - Never silently falls back to mock providers when credentials are missing.
        """
        provided_ids = [r.strip() for r in (user_provided_resource_ids or []) if r.strip()]
        if not self._flags_enabled():
            blocked_goal = LearningGoal(learner_id=learner_id, raw_goal=raw_goal.strip())
            res = ResourceDiscoveryResult(
                learning_goal=blocked_goal,
                acquisition_mode=resolve_resource_acquisition_mode(
                    provided_ids, request_extra_search=request_extra_search
                ),
                user_provided_resource_ids=provided_ids,
                discovery_status=DiscoveryStatus.BLOCKED,
                limitations=[
                    "Discovery disabled by feature flags "
                    "(LEARNING_EXPERIENCE_COMPILER_ENABLED / "
                    "AUTONOMOUS_RESOURCE_DISCOVERY_ENABLED)."
                ],
            )
            self.repository.save(res)
            return res

        goal, is_blocked, needs_clarification, parse_lims = await parse_learning_goal(
            learner_id=learner_id,
            raw_goal=raw_goal,
            config=self.config,
            learner_context=learner_context,
            llm_caller=self._llm_caller,
        )
        mode = resolve_resource_acquisition_mode(
            provided_ids, request_extra_search=request_extra_search
        )
        if is_blocked:
            res = ResourceDiscoveryResult(
                learning_goal=goal,
                learner_context_ref=learner_id if learner_context else None,
                acquisition_mode=mode,
                user_provided_resource_ids=provided_ids,
                unresolved_information=list(goal.unresolved_information),
                discovery_status=DiscoveryStatus.BLOCKED,
                limitations=parse_lims,
            )
            self.repository.save(res)
            return res

        if needs_clarification:
            res = ResourceDiscoveryResult(
                learning_goal=goal,
                learner_context_ref=learner_id if learner_context else None,
                acquisition_mode=mode,
                user_provided_resource_ids=provided_ids,
                unresolved_information=list(goal.unresolved_information),
                discovery_status=DiscoveryStatus.NEEDS_CLARIFICATION,
                limitations=parse_lims,
            )
            self.repository.save(res)
            return res

        if mode == ResourceAcquisitionMode.USER_PROVIDED_RESOURCES:
            res = ResourceDiscoveryResult(
                learning_goal=goal,
                learner_context_ref=learner_id if learner_context else None,
                acquisition_mode=mode,
                user_provided_resource_ids=provided_ids,
                unresolved_information=list(goal.unresolved_information),
                discovery_status=DiscoveryStatus.COMPLETED,
                limitations=parse_lims,
            )
            self.repository.save(res)
            return res

        return await self._execute_discovery_pipeline(
            goal=goal,
            learner_context_ref=learner_id if learner_context else None,
            mode=mode,
            user_provided_resource_ids=provided_ids,
            excluded_resource_ids=excluded_resource_ids,
            missing_competencies=None,
            missing_evidence_requirements=None,
            search_budget=self.config.max_provider_requests,
            initial_limitations=parse_lims,
        )

    async def discover_supplementary_resources(
        self,
        learning_goal: LearningGoal,
        missing_competencies: list[str],
        missing_evidence_requirements: list[str],
        excluded_resource_ids: list[str] | None = None,
        search_budget: int | None = None,
    ) -> ResourceDiscoveryResult:
        """
        Input:
            learning_goal (LearningGoal): Previously parsed structured goal.
            missing_competencies (list[str]): Gaps identified by Module 11/12.
            missing_evidence_requirements (list[str]): Missing reference modalities/evidence.
            excluded_resource_ids (list[str] | None): Existing resource IDs/URLs to skip.
            search_budget (int | None): Optional max provider request cap override.

        Processing:
            1. Enforce feature flags strictly.
            2. Force `HYBRID_RESOURCE_DISCOVERY` mode and plan targeted gap queries.
            3. Execute bounded search, normalize, dedupe, filter, and persist.

        Output:
            ResourceDiscoveryResult: Supplementary discovery candidates and telemetry.

        Edge Cases Considered:
            - Returns `BLOCKED` cleanly when feature flags are disabled.
            - Respects `excluded_resource_ids` so already-acquired resources are skipped.
        """
        if not self._flags_enabled():
            res = ResourceDiscoveryResult(
                learning_goal=learning_goal,
                acquisition_mode=ResourceAcquisitionMode.HYBRID_RESOURCE_DISCOVERY,
                discovery_status=DiscoveryStatus.BLOCKED,
                limitations=["Discovery disabled by feature flags."],
            )
            self.repository.save(res)
            return res

        budget = (
            min(search_budget, self.config.max_provider_requests)
            if search_budget is not None
            else self.config.max_provider_requests
        )
        return await self._execute_discovery_pipeline(
            goal=learning_goal,
            learner_context_ref=learning_goal.learner_id,
            mode=ResourceAcquisitionMode.HYBRID_RESOURCE_DISCOVERY,
            user_provided_resource_ids=list(excluded_resource_ids or []),
            excluded_resource_ids=excluded_resource_ids,
            missing_competencies=missing_competencies,
            missing_evidence_requirements=missing_evidence_requirements,
            search_budget=max(1, budget),
            initial_limitations=[],
        )

    async def _execute_discovery_pipeline(
        self,
        goal: LearningGoal,
        learner_context_ref: str | None,
        mode: ResourceAcquisitionMode,
        user_provided_resource_ids: list[str],
        excluded_resource_ids: list[str] | None,
        missing_competencies: list[str] | None,
        missing_evidence_requirements: list[str] | None,
        search_budget: int,
        initial_limitations: list[str],
    ) -> ResourceDiscoveryResult:
        """
        Input:
            goal (LearningGoal): Validated learning goal.
            learner_context_ref (str | None): Optional context reference.
            mode (ResourceAcquisitionMode): Active acquisition mode.
            user_provided_resource_ids (list[str]): Caller-supplied resource IDs.
            excluded_resource_ids (list[str] | None): IDs/URLs excluded from output.
            missing_competencies (list[str] | None): Optional gap competencies.
            missing_evidence_requirements (list[str] | None): Optional gap modalities.
            search_budget (int): Maximum provider requests allowed for this call.
            initial_limitations (list[str]): Notes accumulated during goal parsing.

        Processing:
            1. Plan queries using configured eligible provider names.
            2. Execute search plan concurrently via `SearchExecutor`.
            3. Normalize, deduplicate, and safety-filter candidates.
            4. Compute honest `discovery_status` (`COMPLETED`, `PARTIAL`, or `FAILED`).
            5. Persist and return `ResourceDiscoveryResult`.

        Output:
            ResourceDiscoveryResult: Complete auditable discovery output.

        Edge Cases Considered:
            - Distinguishes `PARTIAL` (some providers failed/unconfigured) from `FAILED`
              (no provider succeeded and zero candidates discovered).
        """
        eligible_names = [
            p.get_capabilities().provider_name
            for p in self.providers
            if p.get_capabilities().is_configured
        ]
        search_plan = await generate_search_plan(
            goal=goal,
            config=self.config,
            eligible_providers=eligible_names,
            missing_competencies=missing_competencies,
            missing_evidence_requirements=missing_evidence_requirements,
            llm_caller=self._llm_caller,
        )
        raw_hits, stats, used = await self.executor.execute_search_plan(
            plan=search_plan,
            providers=self.providers,
            max_provider_requests=search_budget,
        )
        normalized = normalize_search_results(raw_hits)
        unique, dropped_dups = deduplicate_resource_candidates(normalized)
        accepted, rejected = filter_resource_candidates(
            unique,
            excluded_resource_ids=excluded_resource_ids,
            max_url_length=self.config.max_url_length,
        )
        for dup_cand, reason in dropped_dups:
            rejected.append(
                RejectedCandidate(
                    candidate_id=dup_cand.candidate_id,
                    canonical_url=dup_cand.canonical_url,
                    provider=dup_cand.provider,
                    title=dup_cand.title,
                    reason=reason,
                )
            )

        had_errors = any(st.failed > 0 or st.timed_out > 0 or st.errors for st in stats)
        any_succeeded = any(st.succeeded > 0 or st.cache_hits > 0 for st in stats)
        if not any_succeeded and not accepted:
            status = DiscoveryStatus.FAILED
        elif had_errors:
            status = DiscoveryStatus.PARTIAL
        else:
            status = DiscoveryStatus.COMPLETED

        limitations = list(initial_limitations) + list(search_plan.limitations)
        if any(not p.get_capabilities().is_configured for p in self.providers):
            missing = [
                p.get_capabilities().provider_name
                for p in self.providers
                if not p.get_capabilities().is_configured
            ]
            limitations.append(
                f"Unconfigured search provider(s) skipped (missing credentials): "
                f"{', '.join(missing)}."
            )

        result = ResourceDiscoveryResult(
            learning_goal=goal,
            learner_context_ref=learner_context_ref,
            acquisition_mode=mode,
            search_plan=search_plan,
            user_provided_resource_ids=user_provided_resource_ids,
            discovered_candidates=accepted,
            rejected_candidates=rejected,
            provider_stats=stats,
            queries_executed=len(search_plan.queries),
            provider_requests_used=used,
            unresolved_information=list(goal.unresolved_information),
            discovery_status=status,
            limitations=limitations,
        )
        self.repository.save(result)
        return result
