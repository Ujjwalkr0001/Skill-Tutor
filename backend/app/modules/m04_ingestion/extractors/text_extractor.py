"""Deterministic plain-text and Markdown structure extraction."""

from __future__ import annotations

import re

_HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$")
_STEP_PATTERN = re.compile(r"^(?:\d+[.)]|[-*])\s+(.+)$")
_CODE_FENCE_PATTERN = re.compile(r"```[\w+-]*\n(.*?)```", re.DOTALL)


def extract_plain_text(content: str) -> list[dict[str, object]]:
    """
    Input:
        content (str):
            Raw UTF-8 plain text resource content.

    Processing:
        1. Split into paragraphs separated by blank lines.
        2. Record character start/end offsets for source provenance.

    Output:
        list[dict[str, object]]:
            Ordered paragraph blocks with `text`, `start_offset`, and `end_offset`.

    Edge Cases Considered:
        - Returns empty list for empty or whitespace-only input.
        - Never executes embedded scripts or instructions.
    """
    if not content or not content.strip():
        return []

    blocks: list[dict[str, object]] = []
    cursor = 0
    for raw_block in re.split(r"(\r?\n\s*\r?\n)", content):
        if raw_block.strip():
            blocks.append(
                {
                    "text": raw_block.strip(),
                    "start_offset": cursor,
                    "end_offset": cursor + len(raw_block),
                }
            )
        cursor += len(raw_block)
    return blocks


def extract_markdown_structure(content: str) -> dict[str, object]:
    """
    Input:
        content (str):
            Raw UTF-8 Markdown content.

    Processing:
        1. Extract fenced code blocks.
        2. Walk lines to collect headings, list/step items, and paragraphs
           while preserving instructional order.

    Output:
        dict[str, object]:
            Structured dict containing `headings`, `steps`, `code_blocks`, and `paragraphs`.

    Edge Cases Considered:
        - Returns empty collections cleanly on empty Markdown input.
    """
    if not content or not content.strip():
        return {"headings": [], "steps": [], "code_blocks": [], "paragraphs": []}

    code_blocks = [match.group(1).strip() for match in _CODE_FENCE_PATTERN.finditer(content)]
    headings: list[str] = []
    steps: list[str] = []
    paragraphs: list[str] = []

    in_code = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not stripped:
            continue

        heading_match = _HEADING_PATTERN.match(stripped)
        if heading_match:
            headings.append(heading_match.group(2).strip())
            continue

        step_match = _STEP_PATTERN.match(stripped)
        if step_match:
            steps.append(step_match.group(1).strip())
            continue

        paragraphs.append(stripped)

    return {
        "headings": headings,
        "steps": steps,
        "code_blocks": code_blocks,
        "paragraphs": paragraphs,
    }
