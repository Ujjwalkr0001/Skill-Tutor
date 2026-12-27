"""Local resource library search provider over existing in-memory or supplied records."""

from __future__ import annotations

from typing import Any

from backend.app.modules.m10_resource_discovery.providers.base import SearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    ProviderCapabilityMetadata,
    SearchResourceType,
)


class LocalResourceSearchProvider(SearchProvider):
    """Searches already-ingested local resource metadata without external network calls."""

    def __init__(self, records: list[dict[str, Any]] | None = None) -> None:
        """
        Input:
            records (list[dict[str, Any]] | None): Optional preloaded local resource dicts.

        Processing:
            1. Store copy of local records list.

        Output:
            None.

        Edge Cases Considered:
            - Defaults to empty list safely.
        """
        self._records = list(records or [])

    def get_capabilities(self) -> ProviderCapabilityMetadata:
        """
        Input:
            None.

        Processing:
            1. Return capability metadata for local zero-cost search.

        Output:
            ProviderCapabilityMetadata: Local provider descriptor.

        Edge Cases Considered:
            - Reports `requires_api_key=False` and `is_configured=True`.
        """
        return ProviderCapabilityMetadata(
            provider_name="local",
            supported_operations=["search_web", "search_documents", "search_videos"],
            supported_resource_types=[
                SearchResourceType.LOCAL,
                SearchResourceType.DOCUMENT,
                SearchResourceType.VIDEO,
            ],
            requires_api_key=False,
            is_configured=True,
            is_mock=False,
            limitations=["Only searches previously indexed local records."],
        )

    def _match(self, query: str) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Keyword query string.

        Processing:
            1. Match any whitespace-separated token against title or description.

        Output:
            list[dict[str, Any]]: Matching local records.

        Edge Cases Considered:
            - Empty query returns empty list.
        """
        tokens = [t for t in query.lower().split() if len(t) >= 2]
        if not tokens:
            return []
        hits: list[dict[str, Any]] = []
        for rec in self._records:
            hay = f"{rec.get('title', '')} {rec.get('description', '')}".lower()
            if any(tok in hay for tok in tokens):
                hits.append(dict(rec))
        return hits

    async def search_web(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Optional limit.

        Processing:
            1. Return matching local records bounded by `max_results`.

        Output:
            list[dict[str, Any]]: Matching local records.

        Edge Cases Considered:
            - Never hits the network.
        """
        return self._match(query)[: int((filters or {}).get("max_results", 6))]

    async def search_documents(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Optional limit.

        Processing:
            1. Filter matching local records to documents.

        Output:
            list[dict[str, Any]]: Matching local document records.

        Edge Cases Considered:
            - Returns empty list when no local documents exist.
        """
        docs = [r for r in self._match(query) if r.get("resource_type") == "document"]
        return docs[: int((filters or {}).get("max_results", 6))]

    async def search_videos(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search text.
            filters (dict[str, Any] | None): Optional limit.

        Processing:
            1. Filter matching local records to videos.

        Output:
            list[dict[str, Any]]: Matching local video records.

        Edge Cases Considered:
            - Returns empty list when no local videos exist.
        """
        vids = [r for r in self._match(query) if r.get("resource_type") == "video"]
        return vids[: int((filters or {}).get("max_results", 6))]
