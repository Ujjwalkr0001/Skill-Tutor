"""YouTube Data API v3 discovery provider (discovery only; zero unauthorized downloads)."""

from __future__ import annotations

from typing import Any

import httpx

from backend.app.modules.m10_resource_discovery.providers.base import SearchProvider
from backend.app.modules.m10_resource_discovery.schemas import (
    ProviderCapabilityMetadata,
    SearchResourceType,
)

_YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"


class YouTubeSearchProvider(SearchProvider):
    """Video discovery adapter using official YouTube Data API v3."""

    def __init__(self, api_key: str, timeout_seconds: float = 10.0) -> None:
        """
        Input:
            api_key (str): `YOUTUBE_API_KEY` (empty marks provider unconfigured).
            timeout_seconds (float): Per-request HTTP timeout in seconds.

        Processing:
            1. Store key and timeout securely without logging secrets.

        Output:
            None.

        Edge Cases Considered:
            - Discovery only; public YouTube URLs do not authorize automatic downloading.
        """
        self._api_key = api_key.strip()
        self._timeout = timeout_seconds

    def get_capabilities(self) -> ProviderCapabilityMetadata:
        """
        Input:
            None.

        Processing:
            1. Return YouTube provider capabilities and configuration state.

        Output:
            ProviderCapabilityMetadata: YouTube capability descriptor.

        Edge Cases Considered:
            - Reports `is_configured=False` honestly when key is unset.
        """
        return ProviderCapabilityMetadata(
            provider_name="youtube",
            supported_operations=["search_videos"],
            supported_resource_types=[SearchResourceType.VIDEO],
            requires_api_key=True,
            is_configured=bool(self._api_key),
            is_mock=False,
            limitations=[
                "Discovery metadata only; does not authorize video download or transcript reuse."
            ],
        )

    async def search_videos(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Video search text.
            filters (dict[str, Any] | None): Optional `max_results` and `language`.

        Processing:
            1. GET YouTube Data API v3 `/search` with `part=snippet&type=video`.
            2. Map items into canonical `https://www.youtube.com/watch?v=<id>` candidates.

        Output:
            list[dict[str, Any]]: Discovered video hits.

        Edge Cases Considered:
            - Raises `RuntimeError` immediately when `YOUTUBE_API_KEY` is missing.
            - Skips items missing a `videoId`.
        """
        if not self._api_key:
            raise RuntimeError("YOUTUBE_API_KEY is not configured.")
        f = filters or {}
        params: dict[str, Any] = {
            "key": self._api_key,
            "q": query,
            "part": "snippet",
            "type": "video",
            "maxResults": max(1, min(20, int(f.get("max_results", 6)))),
        }
        if f.get("language"):
            params["relevanceLanguage"] = str(f["language"])[:2]

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(_YOUTUBE_SEARCH_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

        results: list[dict[str, Any]] = []
        for item in data.get("items") or []:
            vid = (item.get("id") or {}).get("videoId")
            snip = item.get("snippet") or {}
            if not vid:
                continue
            results.append(
                {
                    "provider_resource_id": vid,
                    "title": snip.get("title") or "",
                    "url": f"https://www.youtube.com/watch?v={vid}",
                    "description": snip.get("description"),
                    "author_or_publisher": snip.get("channelTitle"),
                    "publication_date": snip.get("publishedAt"),
                    "resource_type": SearchResourceType.VIDEO.value,
                    "raw": item,
                }
            )
        return results
