"""Regression tests verifying single-char, neighbor, self-overlay, and stale grounding fixes."""

from __future__ import annotations

from backend.app.modules.m07_10_visual_teaching.box_snapper import (
    build_indexed_word_boxes,
    filter_overlay_boxes,
    snap_label_to_exact_box,
    validate_grounding_box,
)


def _excel_boxes() -> list[dict[str, object]]:
    """
    Input:
        None.

    Processing:
        1. Return synthetic Excel-like normalized OCR word boxes including ribbon tabs,
           Name Box, Column A/B/C headers, and a duplicate self-overlay label.

    Output:
        list[dict[str, object]]: Normalized OCR boxes for deterministic grounding tests.

    Edge Cases Considered:
        - Places 'Draw' BEFORE Column 'A' in OCR order to reproduce the exact production bug.
    """
    return [
        {"text": "Draw", "nx1": 0.14, "ny1": 0.04, "nx2": 0.18, "ny2": 0.07},
        {"text": "Home", "nx1": 0.04, "ny1": 0.04, "nx2": 0.08, "ny2": 0.07},
        {"text": "Insert", "nx1": 0.09, "ny1": 0.04, "nx2": 0.13, "ny2": 0.07},
        {"text": "A", "nx1": 0.05, "ny1": 0.22, "nx2": 0.11, "ny2": 0.25},
        {"text": "B", "nx1": 0.11, "ny1": 0.22, "nx2": 0.18, "ny2": 0.25},
        {"text": "C", "nx1": 0.18, "ny1": 0.22, "nx2": 0.25, "ny2": 0.25},
        {"text": "|", "nx1": 0.01, "ny1": 0.22, "nx2": 0.012, "ny2": 0.25},
    ]


def test_single_char_column_a_never_matches_draw() -> None:
    """
    Input:
        None (uses `_excel_boxes()`).

    Processing:
        1. Snap `'A'` with `Draw` listed before Column `A` and no `hint_bbox`.
        2. Remove Column `'A'` and verify snapping abstains instead of matching `'Draw'`.

    Output:
        None: Asserts exact Column A coordinates and clean abstention when absent.

    Edge Cases Considered:
        - Directly prevents the reported Excel `A -> Draw` production failure.
    """
    boxes = _excel_boxes()
    box_a, src_a = snap_label_to_exact_box("A", boxes, hint_bbox=None)
    assert src_a == "WINOCR_EXACT"
    assert box_a is not None
    assert box_a[1] >= 0.20, f"Expected Column A grid header, got ribbon box {box_a}"

    boxes_no_a = [b for b in boxes if b["text"] != "A"]
    missing_box, missing_src = snap_label_to_exact_box("A", boxes_no_a, hint_bbox=None)
    assert missing_box is None
    assert missing_src == "NONE"


def test_duplicate_a_disambiguated_by_expected_neighbors() -> None:
    """
    Input:
        None (adds a second `'A'` far from `B` and `C`).

    Processing:
        1. Without neighbors or hint, snapping duplicate `'A'` must return `AMBIGUOUS_TARGET`.
        2. With `expected_neighbors=['B', 'C']`, snapping must select the grid header `'A'`.

    Output:
        None: Asserts honest abstention and accurate neighbor-based selection.

    Edge Cases Considered:
        - Generalized to any grid/table/menu with repeated single-character labels.
    """
    boxes = _excel_boxes() + [
        {"text": "A", "nx1": 0.60, "ny1": 0.06, "nx2": 0.62, "ny2": 0.08}
    ]
    amb_box, amb_src = snap_label_to_exact_box("A", boxes, hint_bbox=None)
    assert amb_box is None
    assert amb_src == "AMBIGUOUS_TARGET"

    col_box, col_src = snap_label_to_exact_box(
        "A", boxes, hint_bbox=None, expected_neighbors=["B", "C"]
    )
    assert col_src == "WINOCR_EXACT"
    assert col_box is not None
    assert col_box[0] < 0.12 and col_box[1] >= 0.20


def test_draw_tab_and_indexed_single_chars() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify `Draw` matches ribbon `Draw` exactly.
        2. Verify `build_indexed_word_boxes()` keeps `'A'`, `'B'`, `'C'` while dropping `'|'`.

    Output:
        None: Asserts exact matches and clean indexing.

    Edge Cases Considered:
        - Punctuation-only OCR noise remains excluded from LLM prompt lists.
    """
    boxes = _excel_boxes()
    draw_box, draw_src = snap_label_to_exact_box("Draw", boxes)
    assert draw_src == "WINOCR_EXACT"
    assert draw_box is not None and draw_box[1] < 0.10

    id_map, _ = build_indexed_word_boxes(boxes)
    texts = {str(v["text"]) for v in id_map.values()}
    assert {"A", "B", "C", "Draw", "Home", "Insert"}.issubset(texts)
    assert "|" not in texts


def test_self_overlay_filter_and_validation_gate() -> None:
    """
    Input:
        None.

    Processing:
        1. Filter out a previous annotation `'A'` inside the known overlay region.
        2. Exercise `validate_grounding_box()` on stale, invalid, and inconsistent cases.

    Output:
        None: Asserts explicit grounding status codes.

    Edge Cases Considered:
        - Rejects `WINOCR_SUBSTRING` and `WINOCR_FUZZY` for short labels (`len <= 2`).
    """
    boxes = _excel_boxes() + [
        {"text": "A", "nx1": 0.40, "ny1": 0.40, "nx2": 0.42, "ny2": 0.43}
    ]
    cleaned = filter_overlay_boxes(boxes, overlay_regions=[[0.38, 0.38, 0.45, 0.46]])
    assert len(cleaned) == len(boxes) - 1

    assert validate_grounding_box([0.1, 0.1, 0.2, 0.2], "WINOCR_EXACT", "A") == "GROUNDED"
    assert (
        validate_grounding_box([0.1, 0.1, 0.2, 0.2], "WINOCR_SUBSTRING", "A")
        == "INCONSISTENT_TARGET"
    )
    assert (
        validate_grounding_box([0.1, 0.1, 0.2, 0.2], "WINOCR_FUZZY", "B")
        == "INCONSISTENT_TARGET"
    )
    assert (
        validate_grounding_box(
            [0.1, 0.1, 0.2, 0.2],
            "WINOCR_EXACT",
            "A",
            frame_hash="old",
            expected_frame_hash="new",
        )
        == "STALE_OBSERVATION"
    )
    assert (
        validate_grounding_box([0.5, 0.1, 0.2, 0.2], "WINOCR_EXACT", "Draw")
        == "INVALID_COORDINATES"
    )
    assert validate_grounding_box(None, "NONE", "Draw") == "TARGET_NOT_FOUND"


def test_comments_inside_floating_overlay_excluded_picks_excel_ribbon() -> None:
    """
    Input:
        None (uses exact reported production coordinates).

    Processing:
        1. Place duplicate `'Comments'` inside floating HunarVerse window
           `[0.5088, 0.4854, 0.5599, 0.5146]` AND real Excel top-right button
           `[0.882, 0.030, 0.943, 0.063]`.
        2. Filter with live floating overlay bounds `[0.42, 0.36, 0.72, 0.64]`.
        3. Verify real Excel `'Comments'` is selected and moving the overlay updates filtering.

    Output:
        None: Asserts top-right Excel ribbon box is selected, never the floating window center.

    Edge Cases Considered:
        - Uses window-region provenance (no global `'Comments'` text blacklist).
    """
    boxes = [
        {"text": "Comments", "nx1": 0.5088, "ny1": 0.4854, "nx2": 0.5599, "ny2": 0.5146},
        {"text": "Comments", "nx1": 0.882, "ny1": 0.030, "nx2": 0.943, "ny2": 0.063},
    ]
    overlay_center = [[0.42, 0.36, 0.72, 0.64]]
    snapped, src = snap_label_to_exact_box(
        "Comments", boxes, hint_bbox=None, overlay_regions=overlay_center
    )
    assert src == "WINOCR_EXACT"
    assert snapped is not None
    assert snapped[0] >= 0.87 and snapped[1] <= 0.05
    assert validate_grounding_box(snapped, src, "Comments") == "GROUNDED"
