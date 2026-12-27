"""Abstract SearchProvider interface exposing explicit capability metadata."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from backend.app.modules.m10_resource_discovery.schemas import ProviderCapabilityMetadata


class SearchProvider(ABC):
    """Base contract for web, document, video, image, audio, and local resource search."""

    @abstractmethod
    def get_capabilities(self) -> ProviderCapabilityMetadata:
        """
        Input:
            None.

        Processing:
            1. Return advertised operations, resource types, and configuration state.

        Output:
            ProviderCapabilityMetadata: Provider capability descriptor.

        Edge Cases Considered:
            - Must never advertise unimplemented operations or fake configuration.
        """

    async def search_web(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search query string.
            filters (dict[str, Any] | None): Optional language/limit/timeout filters.

        Processing:
            1. Raise `NotImplementedError` when provider does not support web search.

        Output:
            list[dict[str, Any]]: Raw provider result items.

        Edge Cases Considered:
            - Unsupported operations fail explicitly rather than returning fabricated hits.
        """
        raise NotImplementedError(f"{self.__class__.__name__} does not support search_web.")

    async def search_documents(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search query string.
            filters (dict[str, Any] | None): Optional filters.

        Processing:
            1. Raise `NotImplementedError` when provider does not support document search.

        Output:
            list[dict[str, Any]]: Raw provider document items.

        Edge Cases Considered:
            - Explicit unsupported signal.
        """
        raise NotImplementedError(f"{self.__class__.__name__} does not support search_documents.")

    async def search_videos(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search query string.
            filters (dict[str, Any] | None): Optional filters.

        Processing:
            1. Raise `NotImplementedError` when provider does not support video search.

        Output:
            list[dict[str, Any]]: Raw provider video items.

        Edge Cases Considered:
            - Discovery only; does not authorize media downloading.
        """
        raise NotImplementedError(f"{self.__class__.__name__} does not support search_videos.")

    async def search_images(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search query string.
            filters (dict[str, Any] | None): Optional filters.

        Processing:
            1. Raise `NotImplementedError` when provider does not support image search.

        Output:
            list[dict[str, Any]]: Raw provider image items.

        Edge Cases Considered:
            - Explicit unsupported signal.
        """
        raise NotImplementedError(f"{self.__class__.__name__} does not support search_images.")

    async def search_audio_resources(
        self, query: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """
        Input:
            query (str): Search query string.
            filters (dict[str, Any] | None): Optional filters.

        Processing:
            1. Raise `NotImplementedError` when provider does not support audio search.

        Output:
            list[dict[str, Any]]: Raw provider audio items.

        Edge Cases Considered:
            - Explicit unsupported signal.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} does not support search_audio_resources."
        )

    async def get_resource_metadata(self, resource_id: str) -> dict[str, Any] | None:
        """
        Input:
            resource_id (str): Provider-specific resource identifier.

        Processing:
            1. Default implementation returns `None` when metadata lookup is unsupported.

        Output:
            dict[str, Any] | None: Raw metadata dict or `None`.

        Edge Cases Considered:
            - Unknown IDs return `None` safely.
        """
        _ = resource_id
        return None
