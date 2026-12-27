"""Mock SearchProvider strictly reserved for deterministic automated tests (never live demo)."""

from __future__ import annotations

import asyncio
from typing import Any

from backend.app.modules.m10_resource_discovery.providers.base import SearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    ProviderCapabilityMetadata,
    SearchResourceType,
)


class MockSearchProvider(SearchProvider):
    """Deterministic fake search provider supporting latency, failure, and timeout simulation."""

    def __init__(
        self,
        name: str = "mock_search",
        results: list[dict[str, Any]] | None = None,
        delay_seconds: float = 0.0,
        fail_with: Exception | None = None,
    ) -> None:
        """
        Input:
            name (str): Provider label.
            results (list[dict[str, Any]] | None): Fixed hits returned on success.
            delay_seconds (float): Simulated latency for timeout tests.
            fail_with (Exception | None): Optional exception raised to test partial failures.

        Processing:
            1. Store simulation parameters.

        Output:
            None.

        Edge Cases Considered:
            - Explicitly advertises `is_mock=True` so live demos never mistake mock hits for real.
        """
        self._name = name
        self._results = list(results or [])
        self._delay = delay_seconds
        self._fail_with = fail_with
        self.call_count = 0

    def get_capabilities(self) -> ProviderCapabilityMetadata:
        """
        Input:
            None.

        Processing:
            1. Return capability descriptor flagged with `is_mock=True`.

        Output:
            ProviderCapabilityMetadata: Mock descriptor.

        Edge Cases Considered:
            - Always flags mock status transparently.
        """
        return ProviderCapabilityMetadata(
            provider_name=self._name,
            supported_operations=[
                "search_web",
                "search_documents",
                "search_videos",
                "search_images",
                "search_audio_resources",
            ],
            supported_resource_types=[
                SearchResourceType.WEB,
                SearchResourceType.DOCUMENT,
                SearchResourceType.VIDEO,
                SearchResourceType.IMAGE,
                SearchResourceType.AUDIO,
            ],
            requires_api_key=False,
            is_configured=True,
            is_mock=True,
            limitations=["Test double only; never valid for live verification."],
        )

    async def _run(self, query: str) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Incoming query text.

        Processing:
            1. Increment call counter, sleep if delayed, raise if configured to fail, else return.

        Output:
            list[dict[str, Any]]: Configured mock results.

        Edge Cases Considered:
            - Preserves exact call count for retry and budget assertions.
        """
        _ = query
        self.call_count += 1
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        if self._fail_with is not None:
            raise self._fail_with
        return [dict(r) for r in self._results]

    async def search_web(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Unused filters.

        Processing:
            1. Delegate to `_run()`.

        Output:
            list[dict[str, Any]]: Mock web hits.

        Edge Cases Considered:
            - Test double only.
        """
        _ = filters
        return await self._run(query)

    async def search_documents(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Unused filters.

        Processing:
            1. Delegate to `_run()`.

        Output:
            list[dict[str, Any]]: Mock document hits.

        Edge Cases Considered:
            - Test double only.
        """
        _ = filters
        return await self._run(query)

    async def search_videos(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Unused filters.

        Processing:
            1. Delegate to `_run()`.

        Output:
            list[dict[str, Any]]: Mock video hits.

        Edge Cases Considered:
            - Test double only.
        """
        _ = filters
        return await self._run(query)

    async def search_images(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Unused filters.

        Processing:
            1. Delegate to `_run()`.

        Output:
            list[dict[str, Any]]: Mock image hits.

        Edge Cases Considered:
            - Test double only.
        """
        _ = filters
        return await self._run(query)

    async def search_audio_resources(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Unused filters.

        Processing:
            1. Delegate to `_run()`.

        Output:
            list[dict[str, Any]]: Mock audio hits.

        Edge Cases Considered:
            - Test double only.
        """
        _ = filters
        return await self._run(query)
