"""SHA-256 content hashing utilities for files and byte payloads."""

from __future__ import annotations

import hashlib
from pathlib import Path

_READ_CHUNK_SIZE = 1024 * 1024


def calculate_content_hash(file_path: Path) -> str:
    """
    Input:
        file_path (Path):
            Path to a local file whose SHA-256 digest should be computed.

    Processing:
        1. Open `file_path` in binary read mode.
        2. Stream file contents in 1 MB chunks into a SHA-256 hasher.
        3. Return the lowercase hexadecimal digest.

    Output:
        str:
            64-character SHA-256 hex digest of the file bytes.

    Edge Cases Considered:
        - Streams large video files incrementally without loading them into memory.
    """
    hasher = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(_READ_CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()


def calculate_bytes_hash(data: bytes) -> str:
    """
    Input:
        data (bytes):
            Raw bytes payload to hash (e.g., normalized transcript JSON).

    Processing:
        1. Compute the SHA-256 digest over `data`.

    Output:
        str:
            64-character SHA-256 hex digest.

    Edge Cases Considered:
        - Handles empty byte payloads cleanly.
    """
    return hashlib.sha256(data).hexdigest()
