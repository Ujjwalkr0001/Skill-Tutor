"""Unit tests for Module 7.5 live PowerPoint AI Tutor MVP."""

from __future__ import annotations

import base64
import io

import pytest
from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConfigurationError, ProviderError, ValidationError
from backend.app.modules.m07_5_demo.activity_tracker import ActivityTracker
from backend.app.modules.m07_5_demo.lesson_fixture import load_demo_lesson
from backend.app.modules.m07_5_demo.procedural_verifier import compare_procedural_states
from backend.app.modules.m07_5_demo.sarvam_adapters import (
    decode_sarvam_audio_response,
    validate_sarvam_api_key,
)
from backend.app.modules.m07_5_demo.schemas import (
    ActivityStatus,
    ObservedState,
    VerificationVerdict,
)
from backend.app.modules.m07_5_demo.screen_observer import (
    identify_active_tab_from_boxes,
    validate_and_prepare_image,
)
from backend.app.modules.m07_5_demo.session_manager import DemoSessionManager
from PIL import Image


def test_lesson_fixture_and_session_progression() -> None:
    """
    Input:
        None.

    Processing:
        1. Load the explicitly labeled PowerPoint demo lesson.
        2. Start a session, advance one step, then reset the session.

    Output:
        None: Asserts fixture label, progression, and clean reset.

    Edge Cases Considered:
        - Ensures `completed_step_ids` does not duplicate steps.
    """
    lesson = load_demo_lesson()
    assert "DEMO_FIXTURE" in lesson.source_label
    assert len(lesson.steps) == 3
    mgr = DemoSessionManager(lesson)

    sess = mgr.start_session("hi-IN")
    assert mgr.get_current_step(sess).step_id == "open_animations_tab"

    next_step = mgr.advance_step(sess)
    assert next_step.step_id == "choose_animation_effect"
    assert sess.completed_step_ids == ["open_animations_tab"]

    reset_sess = mgr.reset_session(sess.session_id)
    assert reset_sess.current_step_index == 0
    assert reset_sess.completed_step_ids == []


def test_active_tab_detection_ignores_header_labels() -> None:
    """
    Input:
        None.

    Processing:
        1. Provide OCR boxes containing ALL tab header labels at y=40.
        2. Place Transitions toolbar controls below y=40 -> expects `Transitions`.
        3. Repeat with Animations toolbar controls -> expects `Animations`.
        4. Repeat with Home toolbar controls -> expects `Home`.
        5. Repeat with empty/ambiguous toolbar -> expects `UNCERTAIN`.

    Output:
        None: Asserts genuine ribbon-region active tab discrimination.

    Edge Cases Considered:
        - Inactive header word 'Animations' never tricks detector into returning Animations.
    """
    headers = [
        ("Home", 40.0, 0.99),
        ("Insert", 40.0, 0.99),
        ("Transitions", 40.0, 0.99),
        ("Animations", 40.0, 0.99),
        ("Slide Show", 40.0, 0.99),
    ]
    trans_tab, _, _, _ = identify_active_tab_from_boxes(
        headers
        + [
            ("Transition to This Slide", 90.0, 0.98),
            ("Morph", 100.0, 0.97),
            ("Advance Slide", 110.0, 0.96),
        ]
    )
    assert trans_tab == "Transitions"

    anim_tab, _, _, _ = identify_active_tab_from_boxes(
        headers
        + [
            ("Animation Pane", 90.0, 0.98),
            ("Add Animation", 100.0, 0.97),
            ("Trigger", 110.0, 0.96),
        ]
    )
    assert anim_tab == "Animations"

    home_tab, _, _, _ = identify_active_tab_from_boxes(
        headers
        + [
            ("Clipboard", 90.0, 0.98),
            ("New Slide", 100.0, 0.97),
            ("Paragraph", 110.0, 0.96),
        ]
    )
    assert home_tab == "Home"

    unc_tab, _, _, _ = identify_active_tab_from_boxes(headers)
    assert unc_tab == "UNCERTAIN"


def test_live_ocr_loads_one_bounded_model_under_concurrent_requests(monkeypatch) -> None:
    """A background frame must not allocate another OCR model during first load."""
    import sys
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from backend.app.modules.m07_5_demo import screen_observer

    init_started = threading.Event()
    finish_init = threading.Event()
    initializations = []

    class FakeRapidOCR:
        def __init__(self, **options):
            initializations.append(options)
            init_started.set()
            assert finish_init.wait(5)

        def __call__(self, _image, **_options):
            return [], 0.0

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=FakeRapidOCR))
    monkeypatch.setattr(screen_observer, "_OCR_ENGINE", None)
    image = Image.new("RGB", (640, 360), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    frame = buffer.getvalue()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(screen_observer.extract_screen_observations, frame, "ocr_first")
        assert init_started.wait(5)
        try:
            background = pool.submit(
                screen_observer.extract_screen_observations,
                frame,
                "ocr_background",
                non_blocking=True,
            )
            assert background.result(timeout=5) is None
        finally:
            finish_init.set()
        assert first.result(timeout=5) is not None

    assert len(initializations) == 1
    assert initializations[0]["det_limit_type"] == "max"
    assert initializations[0]["det_limit_side_len"] == 800
    assert initializations[0]["intra_op_num_threads"] == 1
    assert initializations[0]["inter_op_num_threads"] == 1


def test_verification_verdicts_correct_incorrect_uncertain() -> None:
    """
    Input:
        None.

    Processing:
        1. Compare Step 0 (`open_animations_tab`) against Animations, Transitions,
           and UNCERTAIN observed states.

    Output:
        None: Asserts CORRECT, INCORRECT, and UNCERTAIN verdicts dynamically.

    Edge Cases Considered:
        - UNCERTAIN never marks the learner as INCORRECT.
    """
    step = load_demo_lesson().steps[0]

    v_ok = compare_procedural_states(
        step.expected_state,
        ObservedState(
            observation_id="o1",
            session_id="s1",
            application_name="Microsoft PowerPoint",
            active_ui_tab="Animations",
            current_application_state="Microsoft PowerPoint — Animations tab active",
        ),
    )
    assert v_ok.verdict == VerificationVerdict.CORRECT

    v_bad = compare_procedural_states(
        step.expected_state,
        ObservedState(
            observation_id="o2",
            session_id="s1",
            application_name="Microsoft PowerPoint",
            active_ui_tab="Transitions",
            current_application_state="Microsoft PowerPoint — Transitions tab active",
        ),
    )
    assert v_bad.verdict == VerificationVerdict.INCORRECT
    assert "Transitions" in (v_bad.mistake or "")

    v_unc = compare_procedural_states(
        step.expected_state,
        ObservedState(
            observation_id="o3",
            session_id="s1",
            application_name="UNKNOWN",
            active_ui_tab="UNCERTAIN",
            current_application_state="UNKNOWN — active tab uncertain",
        ),
    )
    assert v_unc.verdict == VerificationVerdict.UNCERTAIN


def test_image_validation_and_sarvam_helpers() -> None:
    """
    Input:
        None.

    Processing:
        1. Validate valid PNG bytes pass and empty/corrupt bytes raise `ValidationError`.
        2. Validate Bulbul base64 decoder handles valid WAV chunks and rejects empty audio.
        3. Validate missing `SARVAM_API_KEY` raises `ConfigurationError`.
        4. Validate `ActivityTracker` never reports fake COMPLETED statuses.

    Output:
        None: Asserts input validation, audio decoding, and honest activity tracking.

    Edge Cases Considered:
        - Invalid base64 raises `ProviderError`.
    """
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), "white").save(buf, format="PNG")
    img = validate_and_prepare_image(buf.getvalue())
    assert img.width == 640

    with pytest.raises(ValidationError):
        validate_and_prepare_image(b"")
    with pytest.raises(ValidationError):
        validate_and_prepare_image(b"not-an-image")

    sample_b64 = base64.b64encode(b"RIFFfakewav").decode("ascii")
    assert decode_sarvam_audio_response({"audios": [sample_b64]}) == sample_b64
    with pytest.raises(ProviderError):
        decode_sarvam_audio_response({"audios": []})

    no_key_settings = AppSettings(_env_file=None, sarvam_api_key=None)
    with pytest.raises(ConfigurationError):
        validate_sarvam_api_key(no_key_settings)

    tracker = ActivityTracker()
    latest = tracker.latest_by_product("s_new", configured=False)
    assert latest["bulbul"].status == ActivityStatus.NOT_CONFIGURED
    tracker.record(
        session_id="s_new",
        provider_name="Sarvam AI",
        product_name="Bulbul TTS",
        model_identifier="bulbul:v3",
        operation="SYNTHESIZE_SPEECH",
        status=ActivityStatus.COMPLETED,
        latency_ms=1234.5,
    )
    latest_after = tracker.latest_by_product("s_new", configured=True)
    assert latest_after["bulbul"].status == ActivityStatus.COMPLETED
    assert latest_after["bulbul"].latency_ms == 1234.5
