"""Abstract storage provider interface for resource artifacts."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import BinaryIO, Protocol, runtime_checkable


@runtime_checkable
class StorageProvider(Protocol):
    """Interface for storing, promoting, inspecting, and deleting resource artifacts."""

    async def save_stream(
        self,
        storage_key: str,
        chunks: AsyncIterator[bytes],
        max_bytes: int,
    ) -> tuple[int, str]:
        """
        Input:
            storage_key (str):
                Server-generated relative storage key.
            chunks (AsyncIterator[bytes]):
                Async iterator yielding file byte chunks.
            max_bytes (int):
                Maximum permitted file size in bytes.

        Processing:
            1. Stream chunks incrementally into storage while enforcing `max_bytes`
               and computing SHA-256.

        Output:
            tuple[int, str]:
                `(size_bytes, sha256_hex_digest)`.

        Edge Cases Considered:
            - Removes partial writes if size limit is exceeded or stream fails.
        """
        ...

    def open_resource(self, storage_key: str) -> BinaryIO:
        """
        Input:
            storage_key (str):
                Server-generated relative storage key.

        Processing:
            1. Open the stored object in binary read mode.

        Output:
            BinaryIO:
                Readable binary stream handle.

        Edge Cases Considered:
            - Raises ResourceNotFoundError if the key does not exist.
        """
        ...

    def resource_exists(self, storage_key: str) -> bool:
        """
        Input:
            storage_key (str):
                Server-generated relative storage key.

        Processing:
            1. Check whether the artifact exists in storage.

        Output:
            bool:
                True if present, False otherwise.

        Edge Cases Considered:
            - Rejects traversal keys cleanly.
        """
        ...

    def resolve_path(self, storage_key: str) -> Path:
        """
        Input:
            storage_key (str):
                Server-generated relative storage key.

        Processing:
            1. Resolve and validate the key within the storage root.

        Output:
            Path:
                Absolute local filesystem path inside storage root (internal use only).

        Edge Cases Considered:
            - Rejects path traversal attempts outside the storage root.
        """
        ...

    def promote_temporary_resource(self, temp_key: str, target_key: str) -> Path:
        """
        Input:
            temp_key (str):
                Relative key under temporary storage.
            target_key (str):
                Permanent relative storage key.

        Processing:
            1. Move the validated temporary file to its permanent location atomically.

        Output:
            Path:
                Internal filesystem path of the promoted artifact.

        Edge Cases Considered:
            - Creates parent directories automatically.
        """
        ...

    def delete_resource(self, storage_key: str) -> bool:
        """
        Input:
            storage_key (str):
                Relative storage key to remove.

        Processing:
            1. Delete the stored file if it exists.

        Output:
            bool:
                True if deleted, False if already absent.

        Edge Cases Considered:
            - Safe and idempotent when called on missing keys.
        """
        ...
