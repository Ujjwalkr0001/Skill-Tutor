"""Module 26.6 unit tests for incremental structured LLM-to-TTS streaming parser."""

from __future__ import annotations

from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
    IncrementalTutorStreamParser,
    contains_json_fragment,
)


def test_incremental_parser_suppresses_metadata_and_emits_ordered_phrases() -> None:
    """
    Input:
        None.

    Processing:
        1. Feed chunked SSE deltas containing structured headers and two multilingual steps.
        2. Flush trailing buffer.

    Output:
        None: Asserts zero raw header leakage, ordered sequence numbers, and preserved metadata.

    Edge Cases Considered:
        - Tests split tokens across header keys, target IDs, and Hindi danda (`।`).
    """
    parser = IncrementalTutorStreamParser()
    chunks = [
        "REPLY_LANG: hi-IN | STYLE: hin",
        "glish | LOCK: KEEP\n",
        "INTENT: SPONTANEOUS_QUESTION\n",
        "ACTION: ASK_CONCEPTUAL_QUESTION\n",
        "ASSESSMENT: PARTIALLY_UNDERSTOOD\n",
        "RATIONALE: check understanding\n",
        "NEXT: WAIT_ANSWER\n",
        "STEP 1 | TARGET: B5,B7 | SAY: Home tab se aap font aur alignment badal sakte ho।\n",
        "STEP 2 | TARGET: NONE | SAY: Kya aap AutoSum button dhoond sakte ho?",
    ]
    events = []
    for ch in chunks:
        events.extend(parser.feed(ch))
    events.extend(parser.flush())

    assert len(events) == 2
    assert [e.seq for e in events] == [1, 2]
    assert events[0].reply_lang == "hi-IN"
    assert events[0].reply_style == "hinglish"
    assert events[0].action == "ASK_CONCEPTUAL_QUESTION"
    assert events[0].assessment == "PARTIALLY_UNDERSTOOD"
    assert events[0].target_ids == ["B5", "B7"]
    assert "REPLY_LANG" not in events[0].say_text
    assert "TARGET" not in events[0].say_text
    assert events[1].target_ids == []
    assert events[1].say_text.endswith("?")


def test_structured_target_requires_explicit_confidence() -> None:
    parser = IncrementalTutorStreamParser()
    events = parser.feed(
        '{"speech":"Point there.","needs_screen":true,"target_ids":["B4"]}\n'
        '{"speech":"Point here.","needs_screen":true,"target_confident":true,"target_ids":["B5"]}\n'
    )
    assert [event.target_confident for event in events] == [False, True]


def test_standalone_lock_header_never_becomes_speech() -> None:
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native\nLOCK: KEEP\n"
        "INTENT: SPONTANEOUS_QUESTION\nNEXT: WAIT_ACTION\n\n"
        '{"speech":"Look at the visible tab.","needs_screen":false,"target_ids":[]}\n'
        '{"speech":"Can you find it?","needs_screen":false,"target_ids":[]}'
    )
    for split_at in range(len(raw) + 1):
        parser = IncrementalTutorStreamParser()
        events = parser.feed(raw[:split_at])
        events.extend(parser.feed(raw[split_at:]))
        events.extend(parser.flush())
        assert [event.say_text for event in events] == [
            "Look at the visible tab.", "Can you find it?"
        ]


def test_real_structured_reply_never_leaks_for_any_two_chunk_split() -> None:
    raw = (
        '{"speech":"Please select the visible cell.","needs_screen":false,'
        '"target_confident":false,"target_ids":[]}'
    )
    for split_at in range(len(raw) + 1):
        parser = IncrementalTutorStreamParser()
        events = parser.feed(raw[:split_at])
        events.extend(parser.feed(raw[split_at:]))
        events.extend(parser.flush())
        assert [event.say_text for event in events] == ["Please select the visible cell."]
        assert all("speech" not in event.say_text for event in events)
        assert all("target_ids" not in event.say_text for event in events)
        assert all("{" not in event.say_text and "}" not in event.say_text for event in events)


def test_structured_reply_handles_fence_escapes_and_plain_text() -> None:
    fenced = '```json\n{"speech":"Say \\\"hello\\\" now.","needs_screen":false,"target_ids":[]}\n```'
    parser = IncrementalTutorStreamParser()
    events = parser.feed(fenced[:19])
    events.extend(parser.feed(fenced[19:]))
    events.extend(parser.flush())
    assert [event.say_text for event in events] == ['Say "hello" now.']

    plain = IncrementalTutorStreamParser()
    assert plain.feed("Please choose the visible target.") == []
    assert [event.say_text for event in plain.flush()] == ["Please choose the visible target."]


def test_truncated_structured_reply_is_silent() -> None:
    parser = IncrementalTutorStreamParser()
    assert parser.feed('{"speech":"Do not speak this",') == []
    assert parser.flush() == []


def test_nonstream_parser_decodes_speech_only_and_rejects_truncation() -> None:
    from backend.app.modules.m12_checkpoint3.pedagogy import parse_pedagogical_output

    raw = '{"speech":"Only this sentence.","needs_screen":false,"target_ids":[]}'
    decision = parse_pedagogical_output(raw, {})
    assert decision.spoken_reply == "Only this sentence."
    assert parse_pedagogical_output('{"speech":"Never speak",', {}).spoken_reply == ""


def test_three_object_live_log_never_leaks_json_at_any_chunk_boundary() -> None:
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        "INTENT: SPONTANEOUS_QUESTION | ACTION: CLARIFY_REQUEST\n"
        "ASSESSMENT: UNVERIFIABLE\nCONCEPT: les_1_1_s1\n"
        "RATIONALE: Learner claims to have opened workspace but no screen evidence is visible to confirm.\n"
        "NEXT: WAIT_ANSWER\n\n"
        '{"speech":"मुझे अभी आपकी स्क्रीन दिखाई नहीं दे रही है, इसलिए मैं पक्का नहीं कर पा रहा हूँ।","needs_screen":true,"target_confident":false,"target_ids":[]}\n'
        '{"speech":"कृपया एक बार फिर से अपना workspace खोलें और बताएं कि अब स्क्रीन पर क्या दिख रहा है।","needs_screen":true,"target_confident":false,"target_ids":[]}\n'
        '{"speech":"उदाहरण के लिए, अगर Excel की विंडो खुल गई है और उसमें रिबन या फॉर्मूला बार दिख रहा है, तो मुझे बताएं।","needs_screen":false,"target_confident":false,"target_ids":[]}'
    )
    expected = [
        "मुझे अभी आपकी स्क्रीन दिखाई नहीं दे रही है, इसलिए मैं पक्का नहीं कर पा रहा हूँ।",
        "कृपया एक बार फिर से अपना workspace खोलें और बताएं कि अब स्क्रीन पर क्या दिख रहा है।",
        "उदाहरण के लिए, अगर Excel की विंडो खुल गई है और उसमें रिबन या फॉर्मूला बार दिख रहा है, तो मुझे बताएं।",
    ]
    for split in range(len(raw) + 1):
        parser = IncrementalTutorStreamParser()
        actual = parser.feed(raw[:split]) + parser.feed(raw[split:]) + parser.flush()
        assert [event.say_text for event in actual] == expected, split
        assert all("needs_screen" not in event.say_text and "target_ids" not in event.say_text for event in actual)
    parser = IncrementalTutorStreamParser()
    character_events = []
    for character in raw:
        character_events.extend(parser.feed(character))
    character_events.extend(parser.flush())
    assert [event.say_text for event in character_events] == expected
    assert contains_json_fragment('क्या दिख रहा है।","needs_screen":true,"target_ids":[]}')
    assert contains_json_fragment(r'क्या दिख रहा है।\",\"needs_screen\":true')
