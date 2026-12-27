"""Tavily web and document search provider (official REST API, key optional)."""

from __future__ import annotations

from typing import Any

import httpx

from backend.app.modules.m10_resource_discovery.providers.base import SearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    ProviderCapabilityMetadata,
    SearchResourceType,
)

_TAVILY_SEARCH_URL = "https://api.tavily.com/search"


class TavilySearchProvider(SearchProvider):
    """Web/document discovery adapter backed by Tavily Search REST API."""

    def __init__(self, api_key: str, timeout_seconds: float = 10.0) -> None:
        """
        Input:
            api_key (str): `TAVILY_API_KEY` (empty marks provider unconfigured).
            timeout_seconds (float): Per-request HTTP timeout in seconds.

        Processing:
            1. Store key and timeout without logging secret values.

        Output:
            None.

        Edge Cases Considered:
            - Unconfigured key cleanly exposes `is_configured=False` and refuses live calls.
        """
        self._api_key = api_key.strip()
        self._timeout = timeout_seconds

    def get_capabilities(self) -> ProviderCapabilityMetadata:
        """
        Input:
            None.

        Processing:
            1. Report supported operations and actual API-key configuration status.

        Output:
            ProviderCapabilityMetadata: Tavily capability descriptor.

        Edge Cases Considered:
            - Never reports configured when `TAVILY_API_KEY` is blank.
        """
        return ProviderCapabilityMetadata(
            provider_name="tavily",
            supported_operations=["search_web", "search_documents"],
            supported_resource_types=[SearchResourceType.WEB, SearchResourceType.DOCUMENT],
            requires_api_key=True,
            is_configured=bool(self._api_key),
            is_mock=False,
            limitations=["Returns search snippets only; does not validate educational accuracy."],
        )

    async def _query(self, query: str, max_results: int) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search query string.
            max_results (int): Maximum results requested.

        Processing:
            1. POST to Tavily `/search` with bounded timeout.
            2. Normalize raw hits into common dictionary shape.

        Output:
            list[dict[str, Any]]: Raw normalized hits.

        Edge Cases Considered:
            - Raises `RuntimeError` immediately if API key is missing.
        """
        if not self._api_key:
            raise RuntimeError("TAVILY_API_KEY is not configured.")
        payload = {
            "api_key": self._api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(_TAVILY_SEARCH_URL, json=payload)
            resp.raise_for_status()
            data = resp.json()
        return [
            {
                "title": r.get("title") or "",
                "url": r.get("url") or "",
                "description": r.get("content"),
                "resource_type": SearchResourceType.WEB.value,
                "raw": r,
            }
            for r in (data.get("results") or [])
            if isinstance(r, dict)
        ]

    async def search_web(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Web search text.
            filters (dict[str, Any] | None): Optional `max_results`.

        Processing:
            1. Delegate to `_query()`.

        Output:
            list[dict[str, Any]]: Discovered web hits.

        Edge Cases Considered:
            - Defaults `max_results` to `6`.
        """
        limit = int((filters or {}).get("max_results", 6))
        return await self._query(query, limit)

    async def search_documents(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Document query text.
            filters (dict[str, Any] | None): Optional `max_results`.

        Processing:
            1. Append `filetype:pdf OR guide` cue and mark returned items as `document`.

        Output:
            list[dict[str, Any]]: Discovered document hits.

        Edge Cases Considered:
            - Does not download documents automatically.
        """
        limit = int((filters or {}).get("max_results", 6))
        hits = await self._query(f"{query} pdf guide", limit)
        for h in hits:
            h["resource_type"] = SearchResourceType.DOCUMENT.value
        return hits
