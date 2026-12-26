"""Normalization utilities preserving negations, formulas, code, and units."""

from __future__ import annotations

import re
import unicodedata

from backend.app.modules.m04_ingestion.schemas import SourceArtifact

_MULTI_SPACE = re.compile(r"[ \t]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")


def normalize_text(raw_text: str) -> str:
    """
    Input:
        raw_text (str):
            Original extracted text from any resource modality.

    Processing:
        1. Apply Unicode NFC normalization so Hindi/Devanagari and Latin characters
           normalize consistently without losing diacritics.
        2. Normalize line endings (`\\r\\n` / `\\r` -> `\\n`).
        3. Collapse repeated horizontal spaces and excessive blank lines.
        4. Preserve punctuation, negations, math operators, spreadsheet formulas,
           code syntax, numerical units, and step ordering untouched.

    Output:
        str:
            Normalized text string ready for hashing, chunking, and embedding.

    Edge Cases Considered:
        - Empty or whitespace-only text returns an empty string.
        - Never strips `not`, `never`, `=SUM(...)`, or operators.
    """
    if not raw_text:
        return ""
    nfc = unicodedata.normalize("NFC", raw_text)
    unified = nfc.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_MULTI_SPACE.sub(" ", line).strip() for line in unified.split("\n")]
    joined = "\n".join(lines)
    return _MULTI_NEWLINE.sub("\n\n", joined).strip()


def normalize_source_artifact(artifact: SourceArtifact) -> tuple[str, str]:
    """
    Input:
        artifact (SourceArtifact):
            Module 4 extracted evidence artifact.

    Processing:
        1. Select `original_text` if present, otherwise `visual_description`.
        2. Produce `(original_content, normalized_content)` without mutating the artifact.

    Output:
        tuple[str, str]:
            `(original_text_kept, normalized_text)`.

    Edge Cases Considered:
        - Returns `("", "")` cleanly when neither text nor visual description exists.
    """
    raw = artifact.original_text or artifact.visual_description or ""
    return raw, normalize_text(raw)
