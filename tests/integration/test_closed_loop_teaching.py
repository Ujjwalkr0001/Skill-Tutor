"""Integration tests for closed-loop visual teaching, correction, and progression."""

from __future__ import annotations

from backend.app.modules.m07_9_perception.schemas import BoundingBox, OCRRegionState
from backend.app.modules.m07_10_visual_teaching.enums import (
    ActionLifecycleStatus,
    GroundingOutcome,
    ProgressionDecision,
    VerificationStatus,
)
from backend.app.modules.m07_10_visual_teaching.schemas import TeachingStepSpec
from backend.app.modules.m07_10_visual_teaching.service import VisualTeachingService


def _reg(text: str, x1: int, y1: int, x2: int, y2: int) -> OCRRegionState:
    """
    Input:
        text (str): Label text.
        x1, y1, x2, y2 (int): Box coordinates.

    Processing:
        1. Return an `OCRRegionState` for session `s_ppt`.

    Output:
        OCRRegionState: Constructed region fixture.

    Edge Cases Considered:
        - Uses consistent source ID and generation for test clarity.
    """
    return OCRRegionState(
        region_id=f"reg_{text}",
        session_id="s_ppt",
        source_id="ppt",
        source_generation=1,
        frame_id="f1",
        region_bbox=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
        region_hash="h1",
        recognized_text=text,
        recognition_confidence=0.95,
        detection_confidence=0.95,
        provider_name="RapidOCR",
        model_version="1.4",
        observed_at=100.0,
        last_verified_at=100.0,
        last_updated_at=100.0,
    )


def test_powerpoint_closed_loop_correction_and_automatic_progression() -> None:
    """
    Input:
        Two-step PowerPoint lesson (open Animations tab -> apply Fade animation).

    Processing:
        1. Ground step 1 (`Animations` tab) and verify annotation created.
        2. Simulate `IN_PROGRESS` action -> verify tutor waits without advancing.
        3. Simulate wrong action (`Transitions` tab active) -> corrective annotation emitted.
        4. Simulate correct action (`Animations` tab active) -> old annotation removed,
           next annotation (`Fade`) created automatically with synchronized voice text.
        5. Complete step 2 -> verify `COMPLETE_TASK`.

    Output:
        None (asserts exact verdicts, removals, activations, and progression).

    Edge Cases Considered:
        - Exercises Scenarios A, B, and H without hardcoded coordinates.
    """
    svc = VisualTeachingService()
    steps = [
        TeachingStepSpec(
            step_id="open_anim",
            instruction_text="Animations tab par click karo.",
            target_description="Animations tab",
            target_keywords=["animations"],
            expected_state={"active_tab": "Animations"},
        ),
        TeachingStepSpec(
            step_id="select_fade",
            instruction_text="Fade animation select karo.",
            target_description="Fade button",
            target_keywords=["fade"],
            expected_state={"animation_effect": "Fade"},
            valid_alternatives=[{"animation_shortcut": "Fade"}],
        ),
    ]
    svc.register_lesson_steps("s_ppt", steps)
    regions_step1 = [
        _reg("Home", 10, 20, 70, 45),
        _reg("Transitions", 150, 20, 240, 45),
        _reg("Animations", 250, 20, 350, 45),
    ]

    g1, r1 = svc.ground_and_annotate_current_step("s_ppt", "ppt", 1, "f0", regions_step1)
    assert g1 is not None and g1.visibility_status == GroundingOutcome.GROUNDED
    assert len(r1.annotation_specifications) == 1
    first_ann_id = r1.annotation_specifications[0].annotation_id

    v_prog, r_prog = svc.evaluate_action_and_progress(
        "s_ppt", "ppt", 1, "f1", {"active_tab": "Home"}, ActionLifecycleStatus.IN_PROGRESS
    )
    assert v_prog is not None and v_prog.verification_status == VerificationStatus.IN_PROGRESS
    assert r_prog.response_type == ProgressionDecision.CONTINUE_OBSERVING

    v_wrong, r_wrong = svc.evaluate_action_and_progress(
        "s_ppt",
        "ppt",
        1,
        "f2",
        {"active_tab": "Transitions"},
        ActionLifecycleStatus.COMPLETED,
        next_frame_regions=regions_step1,
        wrong_box=BoundingBox(x1=150, y1=20, x2=240, y2=45),
    )
    assert v_wrong is not None and v_wrong.verification_status == VerificationStatus.INCORRECT
    assert r_wrong.response_type == ProgressionDecision.GENERATE_CORRECTIVE_ANNOTATION
    assert len(r_wrong.annotation_specifications) == 2

    regions_step2 = [_reg("Fade", 80, 70, 140, 100)]
    v_ok, r_ok = svc.evaluate_action_and_progress(
        "s_ppt",
        "ppt",
        1,
        "f3",
        {"active_tab": "Animations"},
        ActionLifecycleStatus.COMPLETED,
        next_frame_regions=regions_step2,
    )
    assert v_ok is not None and v_ok.verification_status == VerificationStatus.CORRECT
    assert r_ok.response_type == ProgressionDecision.ADVANCE_TO_NEXT_STEP
    assert first_ann_id in r_ok.annotation_removal_events
    assert r_ok.annotation_specifications[0].step_id == "select_fade"

    # Valid alternative advances step 2 cleanly to COMPLETE_TASK
    v_alt, r_done = svc.evaluate_action_and_progress(
        "s_ppt",
        "ppt",
        1,
        "f4",
        {"animation_shortcut": "Fade"},
        ActionLifecycleStatus.COMPLETED,
    )
    assert v_alt is not None and v_alt.verification_status == VerificationStatus.VALID_ALTERNATIVE
    assert r_done.response_type == ProgressionDecision.COMPLETE_TASK
    assert svc.lifecycle.list_active("s_ppt") == []


def test_source_change_clears_annotations_without_advancing() -> None:
    """
    Input:
        Active PowerPoint annotation followed by source switch / permission revocation.

    Processing:
        1. Ground step 1 and verify annotation exists.
        2. Trigger `handle_source_change_or_revoke`.
        3. Confirm active annotations are empty and step did NOT advance.

    Output:
        None (asserts safe cleanup and preserved step state).

    Edge Cases Considered:
        - Exercises Scenarios F and I cleanly.
    """
    svc = VisualTeachingService()
    svc.register_lesson_steps(
        "s_ppt",
        [
            TeachingStepSpec(
                step_id="open_anim",
                instruction_text="Click Animations.",
                target_description="Animations tab",
                target_keywords=["animations"],
                expected_state={"active_tab": "Animations"},
            )
        ],
    )
    svc.ground_and_annotate_current_step(
        "s_ppt", "ppt", 1, "f0", [_reg("Animations", 250, 20, 350, 45)]
    )
    assert len(svc.lifecycle.list_active("s_ppt")) == 1

    removed = svc.handle_source_change_or_revoke("s_ppt")
    assert len(removed) == 1
    assert svc.lifecycle.list_active("s_ppt") == []
    assert svc.progression.current_step("s_ppt", svc._steps["s_ppt"]) is not None
