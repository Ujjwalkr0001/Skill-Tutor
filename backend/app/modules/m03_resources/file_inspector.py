"""File signature inspection, MIME validation, filename sanitization, and size limits."""

from __future__ import annotations

import re
from pathlib import Path

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ValidationError
from backend.app.modules.m03_resources.enums import ResourceType

_UNSAFE_NAME_CHARS = re.compile(r"[^A-Za-z0-9._\- ]+")
_EXECUTABLE_PREFIXES = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa")

_EXTENSION_TO_TYPE: dict[str, ResourceType] = {
    ".pdf": ResourceType.PDF,
    ".png": ResourceType.IMAGE,
    ".jpg": ResourceType.IMAGE,
    ".jpeg": ResourceType.IMAGE,
    ".webp": ResourceType.IMAGE,
    ".mp3": ResourceType.AUDIO,
    ".wav": ResourceType.AUDIO,
    ".m4a": ResourceType.AUDIO,
    ".ogg": ResourceType.AUDIO,
    ".mp4": ResourceType.VIDEO,
    ".mov": ResourceType.VIDEO,
    ".mkv": ResourceType.VIDEO,
    ".webm": ResourceType.VIDEO,
    ".txt": ResourceType.TEXT,
    ".md": ResourceType.MARKDOWN,
    ".markdown": ResourceType.MARKDOWN,
}


def sanitize_filename(filename: str) -> str:
    """
    Input:
        filename (str):
            Client-supplied original filename from multipart upload.

    Processing:
        1. Strip whitespace and reject directory traversal markers (`..`, `/`, `\\`).
        2. Remove null bytes and unsafe characters.
        3. Raise ValidationError if the resulting filename is empty.

    Output:
        str:
            Safe display filename (never used directly as a storage path).

    Edge Cases Considered:
        - Rejects `../../etc/passwd`, Windows backslash paths, and empty filenames.
    """
    if not filename or "\x00" in filename:
        raise ValidationError(
            message="Filename is missing or contains invalid null characters.",
            details={"filename": "invalid"},
        )

    cleaned = filename.strip()
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise ValidationError(
            message="Unsafe filename containing path traversal characters.",
            details={"filename": "path_traversal"},
        )

    safe = _UNSAFE_NAME_CHARS.sub("_", cleaned).strip()
    if not safe or safe in {".", ".."}:
        raise ValidationError(
            message="Filename is empty after sanitization.",
            details={"filename": "empty"},
        )
    return safe[:200]


def get_max_size_bytes(resource_type: ResourceType, settings: AppSettings) -> int:
    """
    Input:
        resource_type (ResourceType):
            Detected resource category.
        settings (AppSettings):
            Application settings specifying configurable MB limits.

    Processing:
        1. Map the resource type to its configured MB limit and convert to bytes.

    Output:
        int:
            Maximum permitted file size in bytes.

    Edge Cases Considered:
        - Defaults to text size limit for unknown URL-only types if called defensively.
    """
    limits_mb = {
        ResourceType.PDF: settings.max_pdf_size_mb,
        ResourceType.IMAGE: settings.max_image_size_mb,
        ResourceType.AUDIO: settings.max_audio_size_mb,
        ResourceType.VIDEO: settings.max_video_size_mb,
        ResourceType.TEXT: settings.max_text_size_mb,
        ResourceType.MARKDOWN: settings.max_text_size_mb,
    }
    return limits_mb.get(resource_type, settings.max_text_size_mb) * 1024 * 1024


def validate_file_signature(header: bytes, resource_type: ResourceType) -> str:
    """
    Input:
        header (bytes):
            Leading magic bytes read from the uploaded file.
        resource_type (ResourceType):
            Resource type inferred from the declared filename extension.

    Processing:
        1. Reject known executable headers (`MZ`, `ELF`, Mach-O).
        2. Match leading magic bytes against expected container/document signatures.
        3. Return the verified MIME type string or raise ValidationError on mismatch.

    Output:
        str:
            Detected MIME type string matching the file's actual signature.

    Edge Cases Considered:
        - Rejects executables renamed to `.pdf`, `.png`, or `.mp4`.
        - Notes that magic-byte inspection is not full malware scanning.
    """
    if not header:
        raise ValidationError(message="Uploaded file is empty.", details={"file": "empty"})

    for prefix in _EXECUTABLE_PREFIXES:
        if header.startswith(prefix):
            raise ValidationError(
                message="Executable files are not permitted.",
                details={"signature": "executable_rejected"},
            )

    if resource_type == ResourceType.PDF:
        if header.startswith(b"%PDF-"):
            return "application/pdf"
    elif resource_type == ResourceType.IMAGE:
        if header.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if header.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
            return "image/webp"
    elif resource_type == ResourceType.AUDIO:
        if header.startswith(b"ID3") or (
            len(header) >= 2 and header[:2] in (b"\xff\xfb", b"\xff\xf3")
        ):
            return "audio/mpeg"
        if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
            return "audio/wav"
        if header.startswith(b"OggS"):
            return "audio/ogg"
        if len(header) >= 8 and header[4:8] == b"ftyp":
            return "audio/mp4"
    elif resource_type == ResourceType.VIDEO:
        if len(header) >= 8 and header[4:8] == b"ftyp":
            return "video/mp4"
        if header.startswith(b"\x1a\x45\xdf\xa3"):
            return "video/webm"
    elif resource_type in (ResourceType.TEXT, ResourceType.MARKDOWN) and b"\x00" not in header:
        try:
            header.decode("utf-8")
            return "text/markdown" if resource_type == ResourceType.MARKDOWN else "text/plain"
        except UnicodeDecodeError:
            pass

    raise ValidationError(
        message=f"File content signature does not match declared type '{resource_type.value}'.",
        details={"resource_type": resource_type.value},
    )


def detect_file_type(filename: str, file_path: Path) -> tuple[ResourceType, str]:
    """
    Input:
        filename (str):
            Sanitized original filename.
        file_path (Path):
            Path to the temporary uploaded file on disk.

    Processing:
        1. Look up the lowercase extension in `_EXTENSION_TO_TYPE`.
        2. Read the first 32 bytes from `file_path`.
        3. Verify actual signature via `validate_file_signature()`.

    Output:
        tuple[ResourceType, str]:
            Verified `(resource_type, mime_type)`.

    Edge Cases Considered:
        - Rejects unsupported extensions and MIME/signature mismatches.
    """
    suffix = Path(filename).suffix.lower()
    resource_type = _EXTENSION_TO_TYPE.get(suffix)
    if resource_type is None:
        raise ValidationError(
            message=f"Unsupported file extension: '{suffix}'.",
            details={"extension": suffix or "none"},
        )

    with file_path.open("rb") as handle:
        header = handle.read(32)

    mime_type = validate_file_signature(header, resource_type)
    return resource_type, mime_type
