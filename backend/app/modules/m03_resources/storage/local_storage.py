"""Local filesystem storage implementation with path traversal protection."""

from __future__ import annotations

import hashlib
import shutil
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import BinaryIO

from backend.app.core.exceptions import ResourceNotFoundError, ValidationError


class LocalStorageProvider:
    """Stores learner resources under a strictly confined local root directory."""

    def __init__(self, root_dir: str | Path) -> None:
        """
        Input:
            root_dir (str | Path):
                Base directory under which `raw/` and `temporary/` subdirectories live.

        Processing:
            1. Resolve `root_dir` to an absolute path.
            2. Create `raw/` and `temporary/` subdirectories if absent.

        Output:
            None: Initializes LocalStorageProvider.

        Edge Cases Considered:
            - Safe to instantiate repeatedly when directories already exist.
        """
        self._root = Path(root_dir).resolve()
        (self._root / "raw").mkdir(parents=True, exist_ok=True)
        (self._root / "temporary").mkdir(parents=True, exist_ok=True)

    @property
    def root_dir(self) -> Path:
        """
        Input:
            None.

        Processing:
            1. Return the resolved root directory Path.

        Output:
            Path:
                Absolute root directory path (internal use only).

        Edge Cases Considered:
            - Always returns a resolved path.
        """
        return self._root

    def resolve_path(self, storage_key: str) -> Path:
        """
        Input:
            storage_key (str):
                Server-generated relative storage key (forward-slash separated).

        Processing:
            1. Reject absolute paths, null bytes, or empty keys.
            2. Resolve the candidate path relative to `self._root`.
            3. Verify the resolved path stays strictly inside `self._root`.

        Output:
            Path:
                Validated absolute filesystem path inside storage root.

        Edge Cases Considered:
            - Rejects `../` traversal and Windows drive-letter escapes with ValidationError.
        """
        if not storage_key or "\x00" in storage_key:
            raise ValidationError(message="Invalid storage key.", details={"storage_key": "empty"})

        candidate = Path(storage_key)
        if candidate.is_absolute():
            raise ValidationError(
                message="Absolute storage keys are not allowed.",
                details={"storage_key": "absolute"},
            )

        resolved = (self._root / candidate).resolve()
        try:
            resolved.relative_to(self._root)
        except ValueError as exc:
            raise ValidationError(
                message="Storage key escapes configured storage root.",
                details={"storage_key": "traversal"},
            ) from exc
        return resolved

    def build_temp_key(self, prefix: str = "upload") -> str:
        """
        Input:
            prefix (str):
                Short prefix distinguishing upload vs acquisition temp files.

        Processing:
            1. Generate a unique UUID4 filename under `temporary/`.

        Output:
            str:
                Server-generated relative temporary storage key.

        Edge Cases Considered:
            - Never incorporates client-supplied filenames into the path.
        """
        return f"temporary/{prefix}_{uuid.uuid4().hex}.part"

    def build_artifact_key(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        resource_id: uuid.UUID,
        version_id: uuid.UUID,
        artifact_filename: str,
    ) -> str:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner ID.
            goal_id (uuid.UUID):
                Associated learning goal ID.
            resource_id (uuid.UUID):
                Logical resource ID.
            version_id (uuid.UUID):
                Resource version ID.
            artifact_filename (str):
                Controlled server-side filename (e.g., `original.pdf`, `transcript.json`).

        Processing:
            1. Construct the hierarchical relative key under `raw/`.

        Output:
            str:
                Relative storage key matching the Module 3 layout.

        Edge Cases Considered:
            - Isolates each learner's artifacts under their own UUID directory.
        """
        return f"raw/{learner_id}/{goal_id}/{resource_id}/{version_id}/{artifact_filename}"

    async def save_stream(
        self,
        storage_key: str,
        chunks: AsyncIterator[bytes],
        max_bytes: int,
    ) -> tuple[int, str]:
        """
        Input:
            storage_key (str):
                Server-generated relative destination key.
            chunks (AsyncIterator[bytes]):
                Async stream of uploaded or downloaded byte chunks.
            max_bytes (int):
                Maximum allowed total bytes.

        Processing:
            1. Validate destination path and create parent directories.
            2. Write chunks incrementally while updating SHA-256 and total size.
            3. If total bytes exceed `max_bytes` or stream errors, remove partial file.
            4. Reject zero-byte files cleanly.

        Output:
            tuple[int, str]:
                `(total_bytes, sha256_hex_digest)`.

        Edge Cases Considered:
            - Cleans up partial files on oversized upload, empty upload, or I/O error.
        """
        target = self.resolve_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        hasher = hashlib.sha256()
        total_bytes = 0

        try:
            with target.open("wb") as handle:
                async for chunk in chunks:
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise ValidationError(
                            message=f"File exceeds maximum allowed size of {max_bytes} bytes.",
                            details={"max_bytes": str(max_bytes)},
                        )
                    hasher.update(chunk)
                    handle.write(chunk)
        except Exception:
            if target.exists():
                target.unlink(missing_ok=True)
            raise

        if total_bytes == 0:
            target.unlink(missing_ok=True)
            raise ValidationError(message="Uploaded file is empty.", details={"file": "empty"})

        return total_bytes, hasher.hexdigest()

    def save_bytes(self, storage_key: str, data: bytes) -> tuple[int, str]:
        """
        Input:
            storage_key (str):
                Relative destination key.
            data (bytes):
                In-memory bytes payload (e.g., normalized transcript JSON or metadata).

        Processing:
            1. Validate destination path and create parent directories.
            2. Write bytes and compute SHA-256 digest.

        Output:
            tuple[int, str]:
                `(size_bytes, sha256_hex_digest)`.

        Edge Cases Considered:
            - Used only for small metadata/transcript payloads, never large videos.
        """
        target = self.resolve_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return len(data), hashlib.sha256(data).hexdigest()

    def open_resource(self, storage_key: str) -> BinaryIO:
        """
        Input:
            storage_key (str):
                Relative storage key to open.

        Processing:
            1. Resolve path and verify file exists.
            2. Open and return a binary read handle.

        Output:
            BinaryIO:
                Readable binary stream.

        Edge Cases Considered:
            - Raises ResourceNotFoundError if the artifact file is missing.
        """
        target = self.resolve_path(storage_key)
        if not target.is_file():
            raise ResourceNotFoundError(
                message="Stored resource artifact was not found.",
                details={"storage": "missing"},
            )
        return target.open("rb")

    def resource_exists(self, storage_key: str) -> bool:
        """
        Input:
            storage_key (str):
                Relative storage key.

        Processing:
            1. Validate key and check `is_file()`.

        Output:
            bool:
                True if the file exists inside storage root.

        Edge Cases Considered:
            - Returns False for missing files; raises ValidationError for traversal keys.
        """
        return self.resolve_path(storage_key).is_file()

    def promote_temporary_resource(self, temp_key: str, target_key: str) -> Path:
        """
        Input:
            temp_key (str):
                Relative key of the temporary file.
            target_key (str):
                Relative permanent destination key.

        Processing:
            1. Resolve both keys and confirm temp file exists.
            2. Ensure destination parent directory exists.
            3. Move temporary file to target location using `shutil.move`.

        Output:
            Path:
                Absolute path of the promoted permanent file (internal use only).

        Edge Cases Considered:
            - Raises ResourceNotFoundError if the temporary file is missing.
        """
        source = self.resolve_path(temp_key)
        destination = self.resolve_path(target_key)
        if not source.is_file():
            raise ResourceNotFoundError(
                message="Temporary file to promote was not found.",
                details={"storage": "temp_missing"},
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        return destination

    def delete_resource(self, storage_key: str) -> bool:
        """
        Input:
            storage_key (str):
                Relative storage key to delete.

        Processing:
            1. Resolve path and unlink if present.

        Output:
            bool:
                True if a file was deleted, False if already absent.

        Edge Cases Considered:
            - Idempotent deletion; never raises when file is already removed.
        """
        target = self.resolve_path(storage_key)
        if target.is_file():
            target.unlink(missing_ok=True)
            return True
        return False

    def get_available_bytes(self) -> int:
        """
        Input:
            None.

        Processing:
            1. Query filesystem free disk space at `self._root` via `shutil.disk_usage`.

        Output:
            int:
                Available disk space in bytes.

        Edge Cases Considered:
            - Used by acquisition policy before downloading large media.
        """
        return shutil.disk_usage(self._root).free
