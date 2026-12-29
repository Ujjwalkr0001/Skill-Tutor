"""Fast local word-box extractor (Windows.Media.Ocr) snapping VLM labels to exact pixels."""

from __future__ import annotations

import asyncio
import io
import json
import math
import threading
import time
from typing import Any

_OCR_THREAD_BUSY = threading.Lock()

from PIL import Image


async def extract_word_boxes_fast(
    image_bytes: bytes,
    lang: str = "en",
) -> tuple[list[dict[str, Any]], float]:
    """
    Input:
        image_bytes (bytes):
            Raw authorized full-screen or camera frame bytes.
        lang (str):
            OCR language tag for `Windows.Media.Ocr` (default `en`).

    Processing:
        1. Decode image into RGB Pillow Image.
        2. Run native OS `Windows.Media.Ocr` via `winocr` to obtain pixel-exact
           bounding rectangles for every visible word and line on the FULL frame.
        3. Normalize coordinates to `[0.0, 1.0]` relative to full image dimensions.

    Output:
        tuple[list[dict[str, Any]], float]:
            `(boxes, latency_ms)` where each box holds `text`, `nx1`, `ny1`, `nx2`, `ny2`.

    Edge Cases Considered:
        - Gracefully returns `([], 0.0)` on non-Windows platforms or if `winocr` fails
          so cross-platform / mobile callers remain unaffected.
    """
    if not image_bytes:
        return [], 0.0
    import os

    if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
        return [], 0.0
    t0 = time.perf_counter()
    try:
        import winocr

        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        fw = float(max(1, img.width))
        fh = float(max(1, img.height))
        result = await winocr.recognize_pil(img, lang=lang)
    except Exception:
        # Cross-platform fallback for Linux/Render where Windows.Media.Ocr is unavailable.
        # Prevent overlapping RapidOCR CPU threads when a prior call timed out.
        if not _OCR_THREAD_BUSY.acquire(blocking=False):
            return [], 0.0

        def _run_guarded_ocr() -> tuple[list[dict[str, Any]], float]:
            try:
                return _extract_word_boxes_rapidocr(image_bytes, t0)
            finally:
                _OCR_THREAD_BUSY.release()

        return await asyncio.to_thread(_run_guarded_ocr)

    boxes: list[dict[str, Any]] = []
    for line in result.lines:
        line_words = list(line.words)
        if not line_words:
            continue
        for w in line_words:
            r = w.bounding_rect
            text = str(w.text).strip()
            if not text:
                continue
            boxes.append(
                {
                    "text": text,
                    "nx1": max(0.0, min(1.0, r.x / fw)),
                    "ny1": max(0.0, min(1.0, r.y / fh)),
                    "nx2": max(0.0, min(1.0, (r.x + r.width) / fw)),
                    "ny2": max(0.0, min(1.0, (r.y + r.height) / fh)),
                }
            )
        # Also store full-line box so multi-word UI labels match accurately
        if len(line_words) > 1:
            lx1 = min(w.bounding_rect.x for w in line_words)
            ly1 = min(w.bounding_rect.y for w in line_words)
            lx2 = max(w.bounding_rect.x + w.bounding_rect.width for w in line_words)
            ly2 = max(w.bounding_rect.y + w.bounding_rect.height for w in line_words)
            boxes.append(
                {
                    "text": " ".join(str(w.text).strip() for w in line_words),
                    "nx1": max(0.0, min(1.0, lx1 / fw)),
                    "ny1": max(0.0, min(1.0, ly1 / fh)),
                    "nx2": max(0.0, min(1.0, lx2 / fw)),
                    "ny2": max(0.0, min(1.0, ly2 / fh)),
                }
            )
    return boxes, round((time.perf_counter() - t0) * 1000, 1)


def _extract_word_boxes_rapidocr(
    image_bytes: bytes,
    t0: float,
) -> tuple[list[dict[str, Any]], float]:
    """Extract normalized word/line boxes via the shared CPU-tuned RapidOCR engine."""
    try:
        import numpy as np

        from backend.app.modules.m07_5_demo.screen_observer import _get_ocr_engine

        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        fw = float(max(1, img.width))
        fh = float(max(1, img.height))
        engine = _get_ocr_engine()
        res, _ = engine(np.asarray(img))
    except Exception:
        return [], round((time.perf_counter() - t0) * 1000, 1)

    boxes: list[dict[str, Any]] = []
    for item in res or []:
        if not item or len(item) < 2:
            continue
        quad, text_raw = item[0], item[1]
        text = str(text_raw or "").strip()
        if not text or not quad:
            continue
        try:
            xs = [float(pt[0]) for pt in quad]
            ys = [float(pt[1]) for pt in quad]
        except Exception:
            continue
        lx1 = max(0.0, min(1.0, min(xs) / fw))
        ly1 = max(0.0, min(1.0, min(ys) / fh))
        lx2 = max(0.0, min(1.0, max(xs) / fw))
        ly2 = max(0.0, min(1.0, max(ys) / fh))
        if lx2 <= lx1 or ly2 <= ly1:
            continue
        boxes.append(
            {
                "text": text,
                "nx1": lx1,
                "ny1": ly1,
                "nx2": lx2,
                "ny2": ly2,
            }
        )
    return boxes, round((time.perf_counter() - t0) * 1000, 1)


async def extract_word_boxes_full_2x(
    image_bytes: bytes,
    lang: str = "en",
) -> tuple[list[dict[str, Any]], float]:
    """
    Input:
        image_bytes (bytes): Raw screenshot bytes.
        lang (str): OCR language tag for `Windows.Media.Ocr`.

    Processing:
        1. Upscale the FULL frame 2x with Lanczos (region-agnostic, zero hardcoded zones).
        2. Run a single WinOCR pass (benchmarked 1.87x faster than 2x2 tiling with equal
           8/8 WINOCR_EXACT accuracy on the real Excel frame: 212.5ms vs 397.3ms).

    Output:
        tuple[list[dict[str, Any]], float]: `(normalized_boxes, latency_ms)`.

    Edge Cases Considered:
        - Safe on non-Windows hosts or empty frames (returns `([], 0.0)`).
    """
    if not image_bytes:
        return [], 0.0
    import os

    if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
        return [], 0.0
    t0 = time.perf_counter()
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        # Cap huge 4K frames to avoid unnecessary memory spikes
        if img.width <= 1920 and img.height <= 1200:
            up = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
        else:
            up = img
        buf = io.BytesIO()
        up.save(buf, format="PNG")
    except Exception:
        return [], 0.0
    boxes, _ = await extract_word_boxes_fast(buf.getvalue(), lang=lang)
    return boxes, round((time.perf_counter() - t0) * 1000, 1)


async def extract_word_boxes_tiled_2x(
    image_bytes: bytes,
    lang: str = "en",
) -> tuple[list[dict[str, Any]], float]:
    """
    Input:
        image_bytes (bytes): Raw screenshot bytes.
        lang (str): OCR language tag for `Windows.Media.Ocr`.

    Processing:
        1. Split the FULL frame into 4 overlapping quadrants (`0..0.55`, `0.45..1.0`
           in both axes — zero hardcoded app/ribbon regions!).
        2. Upscale each tile `2x` with Lanczos to recover small/thin UI text anywhere
           on screen (menus, ribbons, sidebars, dialogs, status bars).
        3. Remap tile boxes back into full-frame `[0.0, 1.0]` coordinates and deduplicate.

    Output:
        tuple[list[dict[str, Any]], float]: `(deduped_boxes, latency_ms)`.

    Edge Cases Considered:
        - Safe on non-Windows hosts or empty frames (returns `([], 0.0)`).
    """
    if not image_bytes:
        return [], 0.0
    import os

    if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
        return [], 0.0
    t0 = time.perf_counter()
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception:
        return [], 0.0
    iw, ih = img.size
    tiles = [
        (0.0, 0.0, 0.55, 0.55),
        (0.45, 0.0, 1.0, 0.55),
        (0.0, 0.45, 0.55, 1.0),
        (0.45, 0.45, 1.0, 1.0),
    ]
    all_boxes: list[dict[str, Any]] = []
    seen: set[tuple[str, int, int]] = set()
    for tx1, ty1, tx2, ty2 in tiles:
        px1, py1 = int(iw * tx1), int(ih * ty1)
        px2, py2 = int(iw * tx2), int(ih * ty2)
        tw, th = max(1, px2 - px1), max(1, py2 - py1)
        crop = img.crop((px1, py1, px2, py2)).resize(
            (tw * 2, th * 2), Image.Resampling.LANCZOS
        )
        buf = io.BytesIO()
        crop.save(buf, format="PNG")
        t_boxes, _ = await extract_word_boxes_fast(buf.getvalue(), lang=lang)
        for b in t_boxes:
            nx1 = tx1 + float(b["nx1"]) * (tx2 - tx1)
            ny1 = ty1 + float(b["ny1"]) * (ty2 - ty1)
            nx2 = tx1 + float(b["nx2"]) * (tx2 - tx1)
            ny2 = ty1 + float(b["ny2"]) * (ty2 - ty1)
            key = (str(b["text"]).strip().lower(), round(nx1 * 50), round(ny1 * 50))
            if key in seen:
                continue
            seen.add(key)
            all_boxes.append(
                {
                    "text": b["text"],
                    "nx1": max(0.0, min(1.0, nx1)),
                    "ny1": max(0.0, min(1.0, ny1)),
                    "nx2": max(0.0, min(1.0, nx2)),
                    "ny2": max(0.0, min(1.0, ny2)),
                }
            )
    return all_boxes, round((time.perf_counter() - t0) * 1000, 1)


def _center_dist(box: dict[str, Any], hint: list[float]) -> float:
    """
    Input:
        box (dict[str, Any]):
            Normalized candidate word box (`nx1, ny1, nx2, ny2`).
        hint (list[float]):
            Gemma 4 approximate normalized bbox `[x1, y1, x2, y2]`.

    Processing:
        1. Compute Euclidean distance between candidate center and hint center.

    Output:
        float:
            Center-to-center distance in normalized screen space.

    Edge Cases Considered:
        - Returns 0.0 when hint matches center exactly.
    """
    bcx = (float(box["nx1"]) + float(box["nx2"])) / 2.0
    bcy = (float(box["ny1"]) + float(box["ny2"])) / 2.0
    hcx = (hint[0] + hint[2]) / 2.0
    hcy = (hint[1] + hint[3]) / 2.0
    return math.hypot(bcx - hcx, bcy - hcy)


def _pad_box(box: list[float], pad_x: float = 0.006, pad_y: float = 0.008) -> list[float]:
    """
    Input:
        box (list[float]):
            Normalized `[x1, y1, x2, y2]` coordinates.
        pad_x (float):
            Horizontal normalized padding added on left and right.
        pad_y (float):
            Vertical normalized padding added on top and bottom.

    Processing:
        1. Expand box outward by `(pad_x, pad_y)` and clamp inside `[0.0, 1.0]`.

    Output:
        list[float]:
            Padded normalized `[x1, y1, x2, y2]` rounded to 4 decimals.

    Edge Cases Considered:
        - Prevents negative coordinates or overflow past screen edges.
    """
    return [
        round(max(0.0, box[0] - pad_x), 4),
        round(max(0.0, box[1] - pad_y), 4),
        round(min(1.0, box[2] + pad_x), 4),
        round(min(1.0, box[3] + pad_y), 4),
    ]


def build_indexed_word_boxes(
    word_boxes: list[dict[str, Any]],
    max_items: int = 220,
) -> tuple[dict[str, dict[str, Any]], str]:
    """
    Input:
        word_boxes (list[dict[str, Any]]):
            Raw normalized word and multi-word line boxes from `extract_word_boxes_fast()`.
        max_items (int):
            Maximum number of indexed UI entries formatted for the LLM prompt.

    Processing:
        1. Keep non-empty OCR tokens and discard punctuation-only noise.
        2. Group nearby words into positional lines before assigning any IDs.
        3. Sort grouped elements **row-wise, left-to-right**.
        4. Assign stable sequential IDs (`B0`, `B1`, ...) and format a compact table.

    Output:
        tuple[dict[str, dict[str, Any]], str]:
            `(id_to_box_map, formatted_row_wise_id_list)`.

    Edge Cases Considered:
        - Empty `word_boxes` yields `({}, "")`.
        - Preserves full multi-word bounding boxes so phrases like `"Debug Console"`
          are covered completely in a single ID.
    """
    # Allow 1-char alphanumeric labels (for grids and compact controls) while
    # still skipping noisy punctuation-only OCR specks.
    filtered = [
        b
        for b in word_boxes
        if (
            (len(str(b.get("text", "")).strip()) == 1 and str(b.get("text", "")).strip().isalnum())
            or 2 <= len(str(b.get("text", "")).strip()) <= 40
        )
    ]
    grouped = _group_ocr_elements(filtered)

    id_map: dict[str, dict[str, Any]] = {}
    lines: list[str] = []
    for box in grouped:
        text = str(box["text"]).strip()
        bid = f"B{len(id_map)}"
        id_map[bid] = box
        control_type = str(box.get("control_type") or box.get("type") or "unknown")
        region = str(box.get("region") or box.get("screen_region") or "unknown")
        parent = str(box.get("parent") or box.get("parent_label") or "unknown")
        box["control_type"] = control_type
        box["region"] = region
        box["parent"] = parent
        lines.append(
            f'{bid}: {text} | control_type={control_type} | region={region} | parent={parent}'
        )
        if len(id_map) >= max_items:
            break
    return id_map, "\n".join(lines)


def _group_ocr_elements(boxes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group OCR words into positional rows/elements before IDs are assigned."""
    if not boxes:
        return []

    # Remove duplicate OCR observations from tiled/overlapping captures while
    # preserving the first box's metadata.
    unique: list[dict[str, Any]] = []
    for box in boxes:
        text = str(box.get("text", "")).strip()
        cx = (float(box["nx1"]) + float(box["nx2"])) / 2.0
        cy = (float(box["ny1"]) + float(box["ny2"])) / 2.0
        duplicate = any(
            text.casefold() == str(prev.get("text", "")).strip().casefold()
            and abs(cx - ((float(prev["nx1"]) + float(prev["nx2"])) / 2.0)) <= 0.006
            and abs(cy - ((float(prev["ny1"]) + float(prev["ny2"])) / 2.0)) <= 0.006
            for prev in unique
        )
        if not duplicate:
            unique.append(dict(box))

    unique.sort(key=lambda b: (((float(b["ny1"]) + float(b["ny2"])) / 2.0), float(b["nx1"])))
    rows: list[list[dict[str, Any]]] = []
    for box in unique:
        cy = (float(box["ny1"]) + float(box["ny2"])) / 2.0
        height = max(0.001, float(box["ny2"]) - float(box["ny1"]))
        row = next(
            (
                candidate
                for candidate in reversed(rows)
                if abs(cy - ((float(candidate[-1]["ny1"]) + float(candidate[-1]["ny2"])) / 2.0))
                <= max(0.012, height * 0.7)
            ),
            None,
        )
        if row is None:
            rows.append([box])
        else:
            row.append(box)

    grouped: list[dict[str, Any]] = []
    for row_index, row in enumerate(rows):
        row.sort(key=lambda b: float(b["nx1"]))
        current: dict[str, Any] | None = None
        for box in row:
            text = str(box["text"]).strip()
            if current is None:
                current = dict(box)
                current["line_index"] = row_index
                continue
            gap = float(box["nx1"]) - float(current["nx2"])
            current_text = str(current["text"]).strip()
            # Join adjacent words into a line only when neither token is a
            # compact alphanumeric element (e.g. a cell/header token).
            joinable = (
                gap <= 0.008
                and not any(ch.isspace() for ch in current_text + text)
                and len(current_text) > 2
                and len(text) > 2
            )
            if joinable:
                current["text"] = f"{current_text} {text}"
                current["nx2"] = max(float(current["nx2"]), float(box["nx2"]))
                current["ny1"] = min(float(current["ny1"]), float(box["ny1"]))
                current["ny2"] = max(float(current["ny2"]), float(box["ny2"]))
            else:
                grouped.append(current)
                current = dict(box)
                current["line_index"] = row_index
        if current is not None:
            grouped.append(current)

    grouped.sort(key=lambda b: (int(b.get("line_index", 0)), float(b["nx1"])))
    return grouped


def parse_id_selection_response(
    raw_text: str,
    id_map: dict[str, dict[str, Any]],
    pad_x: float = 0.006,
    pad_y: float = 0.009,
) -> tuple[str, list[dict[str, Any]], str]:
    """
    Input:
        raw_text (str):
            Plain LLM output containing:
            `TARGET: B22,B24` (or `TARGET: NONE`) followed by `SAY: <jawab>`.
        id_map (dict[str, dict[str, Any]]):
            Mapping of `B<n>` identifiers to real OCR normalized bounding boxes.
        pad_x (float):
            Horizontal padding around each selected box.
        pad_y (float):
            Vertical padding around each selected box.

    Processing:
        1. Extract spoken text exclusively from `SAY:` (or non-directive prose lines).
        2. Extract all `B<n>` tokens from `TARGET:` (also accepts legacy `ID:` prefix).
        3. Resolve every valid ID strictly from `id_map`, deduplicating while preserving
           order and ignoring unknown/invalid IDs. Never uses LLM-supplied coordinates.

    Output:
        tuple[str, list[dict[str, Any]], str]:
            `(spoken_text, selected_items, status)` where each item in `selected_items`
            contains `id`, `label`, and padded `bbox`, and `status` is `"HIT"` or `"MISS"`.

    Edge Cases Considered:
        - `TARGET: NONE` returns `([], "MISS")` cleanly with no boxes.
        - Unknown IDs (e.g., `B999`) are ignored silently without raising.
        - `TARGET:`, `ID:`, `BOX:`, and `LABEL:` lines never leak into `spoken_text`.
    """
    import re

    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        decode_structured_speech,
        looks_like_structured_reply,
    )

    if looks_like_structured_reply(raw_text):
        structured = decode_structured_speech(raw_text)
        if structured is None:
            return "", [], "MISS"
        raw_text = json.dumps(structured, ensure_ascii=False)

    spoken_lines: list[str] = []
    candidate_ids: list[str] = []
    structured_speech: str | None = None
    try:
        parsed = json.loads(raw_text.strip())
        if isinstance(parsed, dict) and ("speech" in parsed or "target_ids" in parsed):
            structured_speech = str(parsed.get("speech") or "").strip()
            raw_targets = parsed.get("target_ids")
            if isinstance(raw_targets, list):
                candidate_ids.extend(str(item).strip().upper() for item in raw_targets)
    except (ValueError, TypeError):
        pass
    if structured_speech is not None:
        spoken_lines.append(structured_speech)
    for line in raw_text.splitlines():
        if structured_speech is not None:
            break
        clean = line.strip().strip("`")
        if not clean:
            continue
        upper = clean.upper()
        if upper.startswith("TARGET:") or upper.startswith("ID:"):
            payload = clean.split(":", 1)[1].strip()
            if payload.upper() != "NONE":
                candidate_ids.extend(re.findall(r"\bB\d+\b", payload.upper()))
        elif upper.startswith("BOX:") or upper.startswith("LABEL:"):
            continue
        elif upper.startswith("SAY:"):
            spoken_lines.append(clean[4:].strip())
        else:
            spoken_lines.append(clean)

    spoken = sanitize_spoken_text(" ".join(spoken_lines).strip(), candidate_ids, id_map)
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for bid in candidate_ids:
        if bid in seen or bid not in id_map:
            continue
        seen.add(bid)
        entry = id_map[bid]
        raw_box = [
            float(entry["nx1"]),
            float(entry["ny1"]),
            float(entry["nx2"]),
            float(entry["ny2"]),
        ]
        selected.append(
            {
                "id": bid,
                "label": str(entry["text"]).strip(),
                "bbox": _pad_box(raw_box, pad_x, pad_y),
            }
        )
    status = "HIT" if selected else "MISS"
    return spoken, selected, status


def sanitize_spoken_text(
    text: str,
    issued_target_ids: list[str] | tuple[str, ...] | set[str],
    id_map: dict[str, dict[str, Any]],
) -> str:
    """Remove this turn's opaque IDs while preserving visible labels such as cell B1."""
    import re

    cleaned = " ".join(str(text or "").split()).strip()
    for target_id in issued_target_ids:
        tid = str(target_id).strip().upper()
        if not tid or tid not in id_map:
            continue
        visible_label = str(id_map[tid].get("text", "")).strip().upper()
        if visible_label == tid:
            continue
        cleaned = re.sub(
            rf"(?<![A-Za-z0-9_]){re.escape(tid)}(?![A-Za-z0-9_])",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
    return " ".join(cleaned.split()).strip()


def filter_overlay_boxes(
    word_boxes: list[dict[str, Any]],
    overlay_regions: list[list[float]] | None = None,
) -> list[dict[str, Any]]:
    """
    Input:
        word_boxes (list[dict[str, Any]]): Normalized OCR word boxes.
        overlay_regions (list[list[float]] | None): Optional list of `[nx1, ny1, nx2, ny2]`
            rects representing HunarVerse's own overlay window / previous annotations.

    Processing:
        1. Drop any OCR box whose center falls inside a known self-overlay region.

    Output:
        list[dict[str, Any]]: Filtered OCR word boxes excluding self-capture artifacts.

    Edge Cases Considered:
        - Returns `word_boxes` unchanged when `overlay_regions` is empty or None.
    """
    if not overlay_regions:
        return word_boxes
    kept: list[dict[str, Any]] = []
    for b in word_boxes:
        cx = (float(b["nx1"]) + float(b["nx2"])) / 2.0
        cy = (float(b["ny1"]) + float(b["ny2"])) / 2.0
        inside = any(
            reg[0] <= cx <= reg[2] and reg[1] <= cy <= reg[3] for reg in overlay_regions
        )
        if not inside:
            kept.append(b)
    return kept


def validate_grounding_box(
    bbox: list[float] | None,
    source_tag: str,
    label: str | None = None,
    frame_hash: str | None = None,
    expected_frame_hash: str | None = None,
) -> str:
    """
    Input:
        bbox (list[float] | None): Candidate normalized `[nx1, ny1, nx2, ny2]` box.
        source_tag (str): Origin tag (`WINOCR_EXACT`, `WINOCR_SUBSTRING`, `WINOCR_FUZZY`, etc.).
        label (str | None): Requested target label string.
        frame_hash (str | None): Frame hash the OCR box originated from.
        expected_frame_hash (str | None): Hash of the current active frame.

    Processing:
        1. Reject stale frame mismatches (`STALE_OBSERVATION`).
        2. Reject missing/out-of-range/inverted coordinates (`INVALID_COORDINATES`).
        3. Reject substring/fuzzy matches for short ambiguous targets (`len <= 2`)
           so `'A'` can NEVER match `'Draw'` (`INCONSISTENT_TARGET`).

    Output:
        str: Explicit grounding status (`GROUNDED`, `STALE_OBSERVATION`, `TARGET_NOT_FOUND`,
            `INVALID_COORDINATES`, `INCONSISTENT_TARGET`, or `AMBIGUOUS_TARGET`).

    Edge Cases Considered:
        - Never approves degenerate zero-width or zero-height boxes.
    """
    if frame_hash and expected_frame_hash and frame_hash != expected_frame_hash:
        return "STALE_OBSERVATION"
    if bbox is None or source_tag == "NONE":
        return "TARGET_NOT_FOUND"
    if len(bbox) != 4:
        return "INVALID_COORDINATES"
    x1, y1, x2, y2 = (float(v) for v in bbox)
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        return "INVALID_COORDINATES"
    clean = (label or "").strip()
    if len(clean) <= 2 and source_tag in {"WINOCR_SUBSTRING", "WINOCR_FUZZY"}:
        return "INCONSISTENT_TARGET"
    return "GROUNDED"


def _neighbor_score(
    candidate: dict[str, Any],
    all_boxes: list[dict[str, Any]],
    expected_neighbors: list[str] | None,
) -> float:
    """
    Input:
        candidate (dict[str, Any]): Candidate OCR box being scored.
        all_boxes (list[dict[str, Any]]): All visible OCR boxes in the same frame.
        expected_neighbors (list[str] | None): Expected adjacent labels (e.g. `['B', 'C']`).

    Processing:
        1. Count how many `expected_neighbors` appear close to `candidate` on the same
           horizontal row or vertical column (generalized across grids, ribbons, and menus).

    Output:
        float: Non-negative neighbor agreement score (higher = stronger spatial match).

    Edge Cases Considered:
        - Returns 0.0 when no `expected_neighbors` hint is supplied.
    """
    if not expected_neighbors:
        return 0.0
    ccx = (float(candidate["nx1"]) + float(candidate["nx2"])) / 2.0
    ccy = (float(candidate["ny1"]) + float(candidate["ny2"])) / 2.0
    want = {n.strip().lower() for n in expected_neighbors if n.strip()}
    hits = 0.0
    for b in all_boxes:
        txt = str(b.get("text", "")).strip().lower()
        if txt not in want:
            continue
        bcx = (float(b["nx1"]) + float(b["nx2"])) / 2.0
        bcy = (float(b["ny1"]) + float(b["ny2"])) / 2.0
        dist = math.hypot(bcx - ccx, bcy - ccy)
        same_row = abs(bcy - ccy) <= 0.035
        same_col = abs(bcx - ccx) <= 0.045
        if dist <= 0.25 and (same_row or same_col):
            hits += 1.0 + max(0.0, 0.25 - dist)
    return hits


def snap_label_to_exact_box(
    label: str | None,
    word_boxes: list[dict[str, Any]],
    hint_bbox: list[float] | None = None,
    pad_x: float = 0.006,
    pad_y: float = 0.008,
    expected_neighbors: list[str] | None = None,
    overlay_regions: list[list[float]] | None = None,
) -> tuple[list[float] | None, str]:
    """
    Input:
        label (str | None):
            Target UI label chosen semantically by Gemma 4 (e.g. `"Output"` or `"A"`).
        word_boxes (list[dict[str, Any]]):
            Pixel-exact word/line boxes returned by `extract_word_boxes_fast()`.
        hint_bbox (list[float] | None):
            Optional approximate Gemma 4 bbox used only to disambiguate duplicate words.
        pad_x (float):
            Horizontal padding around the snapped box so text stays clearly visible.
        pad_y (float):
            Vertical padding around the snapped box so text stays clearly visible.
        expected_neighbors (list[str] | None):
            Optional expected neighbor labels (e.g. `["B", "C"]` for Column A header).
        overlay_regions (list[list[float]] | None):
            Optional self-overlay regions excluded to prevent self-capture matches.

    Processing:
        1. Filter out any self-overlay boxes (`filter_overlay_boxes`).
        2. Search for exact case-insensitive matches of `label` in `word_boxes`.
           Disambiguate duplicates using `expected_neighbors` (higher score wins), then
           distance to `hint_bbox`.
        3. **CRITICAL FIX:** For short ambiguous labels (`len <= 2`, e.g. `"A"`, `"B"`, `"1"`),
           NEVER fall back to substring (`"a" in "draw"`) or fuzzy matching — return
           `(None, "AMBIGUOUS_TARGET")` or `(None, "NONE")` instead of highlighting `"Draw"`.
        4. For all labels, refuse substring and fuzzy fallback; only refine the
           exact element selected by ID.
        5. Apply visible padding and clamp to `[0.0, 1.0]`.

    Output:
        tuple[list[float] | None, str]:
            `(padded_norm_bbox, source_tag)` where `source_tag` is `WINOCR_EXACT`,
            `AMBIGUOUS_TARGET`, or `NONE`.

    Edge Cases Considered:
        - Single-character `"A"` NEVER matches `"Draw"`, `"Format"`, or `"Name Box"`.
        - Multiple exact `"A"` matches without `expected_neighbors` or `hint_bbox` safely
          abstain (`AMBIGUOUS_TARGET`) rather than guessing blindly.
    """
    filtered_boxes = filter_overlay_boxes(word_boxes, overlay_regions)
    clean = (label or "").strip().lower()
    if clean and filtered_boxes:
        exact = [b for b in filtered_boxes if str(b["text"]).strip().lower() == clean]
        if exact:
            if len(exact) == 1:
                chosen = exact[0]
            elif expected_neighbors:
                scored = [
                    (_neighbor_score(b, filtered_boxes, expected_neighbors), b)
                    for b in exact
                ]
                best_score = max(sc for sc, _ in scored)
                if best_score > 0.0:
                    tied = [b for sc, b in scored if abs(sc - best_score) < 1e-6]
                    chosen = (
                        min(tied, key=lambda b: _center_dist(b, hint_bbox))
                        if hint_bbox is not None
                        else tied[0]
                    )
                elif hint_bbox is not None:
                    chosen = min(exact, key=lambda b: _center_dist(b, hint_bbox))
                else:
                    return None, "AMBIGUOUS_TARGET"
            elif hint_bbox is not None:
                chosen = min(exact, key=lambda b: _center_dist(b, hint_bbox))
            elif len(clean) <= 2:
                # Duplicate short label with no spatial/neighbor context -> refuse to guess
                return None, "AMBIGUOUS_TARGET"
            else:
                chosen = exact[0]
            raw = [chosen["nx1"], chosen["ny1"], chosen["nx2"], chosen["ny2"]]
            return _pad_box(raw, pad_x, pad_y), "WINOCR_EXACT"

        # NEVER run substring or fuzzy matching on 1-2 character targets ('A' must NOT hit 'Draw'!)
        if len(clean) <= 2:
            return None, "NONE"

        # No substring or fuzzy fallback: only the selected element may be refined.
        return None, "NONE"

    return None, "NONE"


async def run_parallel_benchmark(image_path: str) -> None:
    """
    Input:
        image_path (str): Path to local screenshot to inspect.

    Processing:
        1. Extract full-frame word boxes via `extract_word_boxes_fast()` and print timing.

    Output:
        None (prints measured latency and sample matches).

    Edge Cases Considered:
        - Safe diagnostic helper for CLI verification.
    """
    from pathlib import Path

    raw = Path(image_path).read_bytes()
    boxes, ms = await extract_word_boxes_fast(raw)
    print(f"WINOCR_MS={ms} | TOTAL_BOXES={len(boxes)}")
    for b in boxes:
        if b["text"].lower() in ("output", "terminal", "problems", "comments", "explorer"):
            print("  MATCH:", b["text"], _pad_box([b["nx1"], b["ny1"], b["nx2"], b["ny2"]]))


if __name__ == "__main__":
    asyncio.run(run_parallel_benchmark("data/debug_frames/latest_sent_to_llm.jpg"))
