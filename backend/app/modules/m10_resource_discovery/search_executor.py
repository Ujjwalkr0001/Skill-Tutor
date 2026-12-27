"""Bounded async search executor with retries, timeouts, 24h TTL cache, and request caps."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from backend.app.modules.m10_resource_discovery.config import DiscoveryConfig
from backend.app.modules.m10_resource_discovery.providers.base import SearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    ProviderRequestStats,
    SearchPlan,
    SearchQuery,
    SearchResourceType,
)


def _op_for_resource_type(rtype: SearchResourceType) -> str:
    """
    Input:
        rtype (SearchResourceType): Desired resource modality.

    Processing:
        1. Map resource type to the matching `SearchProvider` method name.

    Output:
        str: Provider coroutine name.

    Edge Cases Considered:
        - `LOCAL` maps to `search_web`.
    """
    return {
        SearchResourceType.WEB: "search_web",
        SearchResourceType.DOCUMENT: "search_documents",
        SearchResourceType.VIDEO: "search_videos",
        SearchResourceType.IMAGE: "search_images",
        SearchResourceType.AUDIO: "search_audio_resources",
        SearchResourceType.LOCAL: "search_web",
    }[rtype]


class SearchExecutor:
    """Executes validated SearchPlan queries concurrently within strict safety budgets."""

    def __init__(self, config: DiscoveryConfig) -> None:
        """
        Input:
            config (DiscoveryConfig): Timeout, retries, concurrency, budget, and cache TTL.

        Processing:
            1. Store configuration and initialize 24h TTL result cache.

        Output:
            None.

        Edge Cases Considered:
            - `cache_ttl_seconds=0` disables caching cleanly.
        """
        self._config = config
        self._cache: dict[tuple[str, str, str, str], tuple[float, list[dict[str, Any]]]] = {}

    async def execute_search_plan(
        self,
        plan: SearchPlan,
        providers: list[SearchProvider],
        max_provider_requests: int | None = None,
    ) -> tuple[list[tuple[SearchQuery, str, dict[str, Any]]], list[ProviderRequestStats], int]:
        """
        Input:
            plan (SearchPlan): Validated bounded search queries.
            providers (list[SearchProvider]): Configured search providers.
            max_provider_requests (int | None): Optional budget override (defaults to config).

        Processing:
            1. Build provider stats map and enforce hard `request_budget` across all retries.
            2. Run eligible `(query, provider)` pairs concurrently via `asyncio.Semaphore`.
            3. Check 24h TTL cache before invoking any provider.
            4. Wrap each request in `asyncio.wait_for(..., timeout)` with up to `max_retries`.
            5. Isolate provider failures so healthy providers still return results.

        Output:
            tuple[list[tuple[SearchQuery, str, dict[str, Any]]], list[ProviderRequestStats], int]:
                `(raw_hits, provider_stats, provider_requests_used)`.

        Edge Cases Considered:
            - Partial provider failure or timeout never aborts sibling providers.
            - Budget exhaustion stops further calls cleanly without hanging.
        """
        budget = (
            max_provider_requests
            if max_provider_requests is not None
            else self._config.max_provider_requests
        )
        sem = asyncio.Semaphore(self._config.max_concurrency)
        stats_map: dict[str, ProviderRequestStats] = {}
        raw_hits: list[tuple[SearchQuery, str, dict[str, Any]]] = []
        used_lock = asyncio.Lock()
        requests_used = 0

        for prov in providers:
            caps = prov.get_capabilities()
            stats_map[caps.provider_name] = ProviderRequestStats(provider_name=caps.provider_name)

        async def _run_one(query: SearchQuery, prov: SearchProvider) -> None:
            """
            Input:
                query (SearchQuery): Single search query to execute.
                prov (SearchProvider): Target search provider instance.

            Processing:
                1. Serve from 24h TTL cache when available.
                2. Execute provider method under semaphore, timeout, retry, and request budget.

            Output:
                None (appends hits and stats in place).

            Edge Cases Considered:
                - Isolates provider timeouts and exceptions from sibling tasks.
            """
            nonlocal requests_used
            caps = prov.get_capabilities()
            pname = caps.provider_name
            op_name = _op_for_resource_type(query.intended_resource_type)
            if op_name not in caps.supported_operations:
                return
            if not caps.is_configured:
                stats_map[pname].errors.append("Provider not configured (missing credentials).")
                return

            cache_key = (pname, op_name, query.text.lower(), query.preferred_language.lower())
            now = time.monotonic()
            if self._config.cache_ttl_seconds > 0 and cache_key in self._cache:
                ts, cached_items = self._cache[cache_key]
                if now - ts < self._config.cache_ttl_seconds:
                    stats_map[pname].cache_hits += 1
                    for item in cached_items:
                        raw_hits.append((query, pname, item))
                    return

            async with sem:
                method = getattr(prov, op_name)
                filters = {
                    "max_results": self._config.max_results_per_query,
                    "language": query.preferred_language,
                }
                for attempt in range(self._config.max_retries + 1):
                    async with used_lock:
                        if requests_used >= budget:
                            stats_map[pname].errors.append("Provider request budget exhausted.")
                            return
                        requests_used += 1
                    stats_map[pname].requests_sent += 1
                    t0 = time.perf_counter()
                    try:
                        items = await asyncio.wait_for(
                            method(query.text, filters),
                            timeout=self._config.request_timeout_seconds,
                        )
                        stats_map[pname].total_latency_ms += (time.perf_counter() - t0) * 1000
                        stats_map[pname].succeeded += 1
                        if self._config.cache_ttl_seconds > 0:
                            self._cache[cache_key] = (time.monotonic(), list(items))
                        for item in items:
                            raw_hits.append((query, pname, item))
                        return
                    except TimeoutError:
                        stats_map[pname].total_latency_ms += (time.perf_counter() - t0) * 1000
                        stats_map[pname].timed_out += 1
                        stats_map[pname].errors.append(
                            f"Timeout on attempt {attempt + 1} for query '{query.query_id}'."
                        )
                    except Exception as exc:
                        stats_map[pname].total_latency_ms += (time.perf_counter() - t0) * 1000
                        stats_map[pname].failed += 1
                        stats_map[pname].errors.append(
                            f"Error on attempt {attempt + 1}: {exc}"
                        )
                    if attempt < self._config.max_retries:
                        await asyncio.sleep(0.05 * (attempt + 1))

        tasks: list[asyncio.Task[None]] = []
        for q in plan.queries:
            eligible = set(q.eligible_providers) if q.eligible_providers else None
            for prov in providers:
                pname = prov.get_capabilities().provider_name
                if eligible is not None and pname not in eligible:
                    continue
                tasks.append(asyncio.create_task(_run_one(q, prov)))

        if tasks:
            await asyncio.gather(*tasks)

        for st in stats_map.values():
            st.total_latency_ms = round(st.total_latency_ms, 2)
        return raw_hits, list(stats_map.values()), requests_used
