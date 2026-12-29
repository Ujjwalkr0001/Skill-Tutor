"""Unit tests for HV-026 (sentence-boundary splitting) and HV-027 (target_confident gate)."""

from __future__ import annotations

from backend.app.modules.m07_8_live_conversation.streaming_segmenter import (
    split_sentences,
    trim_to_sentence_boundary,
)
from backend.app.modules.m12_checkpoint3.pedagogy import parse_pedagogical_output


def test_trim_to_sentence_boundary_drops_cut_tail_only_when_truncated() -> None:
    text = "पहले Home टैब खोलें। फिर Insert पर क्लि"
    assert trim_to_sentence_boundary(text, truncated=True) == "पहले Home टैब खोलें।"


def test_trim_to_sentence_boundary_keeps_valid_unpunctuated_final_sentence() -> None:
    text = "पहले Home टैब खोलें। फिर Insert पर क्लिक करें"
    assert trim_to_sentence_boundary(text, truncated=False) == text


def test_trim_to_sentence_boundary_preserves_complete_sentences() -> None:
    text = "First open the Home tab. Then click Bold."
    assert trim_to_sentence_boundary(text) == text
    assert split_sentences(text) == ["First open the Home tab.", "Then click Bold."]


def test_trim_to_sentence_boundary_keeps_single_short_clause() -> None:
    text = "Open the ribbon"
    assert trim_to_sentence_boundary(text) == "Open the ribbon"


def test_parse_pedagogical_output_suppresses_boxes_when_target_not_confident() -> None:
    id_map = {
        "B1": {"text": "Home", "nx1": 0.1, "ny1": 0.1, "nx2": 0.2, "ny2": 0.2},
    }
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        '{"speech":"Home टैब देखें।","needs_screen":true,"target_confident":false,"target_ids":["B1"]}'
    )
    decision = parse_pedagogical_output(raw, id_map)
    assert decision.target_confident is False
    assert decision.selected_boxes == []
    assert decision.snap_status == "MISS"


def test_parse_pedagogical_output_allows_boxes_when_target_confident() -> None:
    id_map = {
        "B1": {"text": "Home", "nx1": 0.1, "ny1": 0.1, "nx2": 0.2, "ny2": 0.2},
    }
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        '{"speech":"Home टैब पर क्लिक करें।","needs_screen":true,"target_confident":true,"target_ids":["B1"]}'
    )
    decision = parse_pedagogical_output(raw, id_map)
    assert decision.target_confident is True
    assert len(decision.selected_boxes) == 1


def test_stream_parser_suppresses_duplicate_plaintext_and_jsonl_speech() -> None:
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        IncrementalTutorStreamParser,
    )

    parser = IncrementalTutorStreamParser()
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        "हाँ, मेरी आवाज़ सुनाई दे रही है।\n"
        '{"speech":"हाँ, मेरी आवाज़ सुनाई दे रही है।","needs_screen":false,"target_confident":false,"target_ids":[]}\n'
    )
    events = parser.feed(raw)
    events.extend(parser.flush())
    assert len(events) == 1
    assert events[0].say_text == "हाँ, मेरी आवाज़ सुनाई दे रही है।"


def test_stream_parser_suppresses_combined_jsonl_repeat_of_plaintext() -> None:
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        IncrementalTutorStreamParser,
    )

    parser = IncrementalTutorStreamParser()
    raw = (
        "REPLY_LANG: en-IN | STYLE: english | LOCK: KEEP\n"
        'The left toolbar shows "Add a heading" and "Add a subheading" right there on the screen.\n'
        'Please click on "Add a heading" now so a text box appears on the canvas.\n'
        '{"speech":"The left toolbar shows Add a heading and Add a subheading. Please click Add a heading now so a text box appears on the canvas.","needs_screen":true,"target_confident":false,"target_ids":["B5"]}\n'
    )
    events = parser.feed(raw)
    events.extend(parser.flush())
    assert len(events) == 2
    assert "Add a heading" in events[0].say_text


def test_validate_grounding_box_contract_for_gpu_direct() -> None:
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        validate_grounding_box,
    )

    # Valid box on matching current frame passes.
    assert (
        validate_grounding_box(
            [0.10, 0.20, 0.30, 0.28],
            "GEMMA_GPU_DIRECT",
            label="Insert",
            frame_hash="abc123",
            expected_frame_hash="abc123",
        )
        == "GROUNDED"
    )
    # Stale frame is rejected.
    assert (
        validate_grounding_box(
            [0.10, 0.20, 0.30, 0.28],
            "GEMMA_GPU_DIRECT",
            label="Insert",
            frame_hash="old_hash",
            expected_frame_hash="new_hash",
        )
        == "STALE_OBSERVATION"
    )
    # Inverted or out-of-range coordinates are rejected.
    assert (
        validate_grounding_box([0.5, 0.2, 0.3, 0.4], "GEMMA_GPU_DIRECT", label="Insert")
        == "INVALID_COORDINATES"
    )
    assert (
        validate_grounding_box([0.1, 0.2, 1.4, 0.4], "GEMMA_GPU_DIRECT", label="Insert")
        == "INVALID_COORDINATES"
    )
    # NONE source is rejected.
    assert validate_grounding_box([0.1, 0.2, 0.3, 0.4], "NONE", label="Insert") != "GROUNDED"

