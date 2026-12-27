"""Unit tests for multi-ID OCR-only TARGET parsing and row-wise multi-word indexing."""

from __future__ import annotations

from backend.app.modules.m07_10_visual_teaching.box_snapper import (
    build_indexed_word_boxes,
    parse_id_selection_response,
)


def _sample_boxes() -> list[dict[str, object]]:
    """
    Input:
        None.

    Processing:
        1. Return synthetic word and multi-word line boxes matching VS Code panel tabs.

    Output:
        list[dict[str, object]]: Normalized sample OCR box dictionaries.

    Edge Cases Considered:
        - Includes a multi-word phrase (`"Debug Console"`) and unsorted row order.
    """
    return [
        {"text": "Terminal", "nx1": 0.40, "ny1": 0.62, "nx2": 0.44, "ny2": 0.64},
        {"text": "Problems", "nx1": 0.23, "ny1": 0.62, "nx2": 0.27, "ny2": 0.64},
        {"text": "Debug Console", "nx1": 0.32, "ny1": 0.62, "nx2": 0.39, "ny2": 0.64},
    ]


def test_row_wise_indexing_preserves_multi_word_labels() -> None:
    """
    Input:
        Unsorted OCR boxes on the same row including `"Debug Console"`.

    Processing:
        1. Index boxes with `build_indexed_word_boxes()`.
        2. Verify left-to-right ordering (`Problems` -> `Debug Console` -> `Terminal`).

    Output:
        None (asserts exact ID ordering and multi-word preservation).

    Edge Cases Considered:
        - Confirms multi-word UI labels remain intact as a single selectable ID.
    """
    id_map, text_table = build_indexed_word_boxes(_sample_boxes())
    assert id_map["B0"]["text"] == "Problems"
    assert id_map["B1"]["text"] == "Debug Console"
    assert id_map["B2"]["text"] == "Terminal"
    assert "B1: Debug Console" in text_table


def test_parse_single_multiple_none_and_invalid_ids() -> None:
    """
    Input:
        Four LLM responses covering: 1 box, 2 boxes + invalid ID, 3 boxes, and NONE.

    Processing:
        1. Parse each response with `parse_id_selection_response()`.
        2. Assert spoken text never contains `TARGET:` or IDs.
        3. Assert invalid IDs (`B999`) are ignored cleanly.

    Output:
        None (asserts exact selected counts, labels, and statuses).

    Edge Cases Considered:
        - Zero LLM coordinates ever accepted or returned.
    """
    id_map, _ = build_indexed_word_boxes(_sample_boxes())

    # 1 box (multi-word!)
    say1, boxes1, st1 = parse_id_selection_response(
        "TARGET: B1\nSAY: Debug Console tab dekho.", id_map
    )
    assert st1 == "HIT"
    assert len(boxes1) == 1
    assert boxes1[0]["label"] == "Debug Console"
    assert say1 == "Debug Console tab dekho."
    assert "TARGET" not in say1

    # 2 valid boxes + 1 invalid ID ignored
    say2, boxes2, st2 = parse_id_selection_response(
        "TARGET: B0,B2,B999\nSAY: Problems aur Terminal dekho.", id_map
    )
    assert st2 == "HIT"
    assert [b["id"] for b in boxes2] == ["B0", "B2"]
    assert say2 == "Problems aur Terminal dekho."

    # 3 boxes
    _say3, boxes3, st3 = parse_id_selection_response(
        "TARGET: B0,B1,B2\nSAY: Teeno tabs dekho.", id_map
    )
    assert st3 == "HIT"
    assert len(boxes3) == 3

    # NONE
    say4, boxes4, st4 = parse_id_selection_response(
        "TARGET: NONE\nSAY: Koi khaas button nahi mila.", id_map
    )
    assert st4 == "MISS"
    assert boxes4 == []
    assert say4 == "Koi khaas button nahi mila."
