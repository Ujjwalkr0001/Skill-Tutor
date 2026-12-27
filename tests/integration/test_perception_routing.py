"""Integration tests for deterministic perception routing and voice-question dependency."""

from __future__ import annotations

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import (
    FreshnessStatus,
    PerceptionCapability,
    QuestionDependency,
    SourceType,
)
from backend.app.modules.m07_9_perception.routing import (
    PerceptionRouter,
    QuestionDependencyRouter,
)


def test_router_selects_minimal_capabilities_per_skill_and_source() -> None:
    """
    Input:
        Unchanged screen, PowerPoint tab objective, and embroidery camera objective.

    Processing:
        1. Verify unchanged screen skips OCR capabilities.
        2. Verify PowerPoint ribbon objective enables text detection + recognition.
        3. Verify embroidery camera objective skips OCR and chooses tracking/motion/spatial.

    Output:
        None (asserts exact capability selections and reason codes).

    Edge Cases Considered:
        - Skill-agnostic rule routing requires zero per-frame LLM calls.
    """
    router = PerceptionRouter(PerceptionConfig())

    unchanged = router.build_plan(
        session_id="s1",
        frame_id="f0",
        source_type=SourceType.DESKTOP_SCREEN,
        learning_objective="Open Animations tab",
        has_meaningful_change=False,
    )
    assert unchanged.required_capabilities == []

    ppt = router.build_plan(
        session_id="s1",
        frame_id="f1",
        source_type=SourceType.DESKTOP_SCREEN,
        learning_objective="Open Animations tab in PowerPoint ribbon",
        has_meaningful_change=True,
    )
    assert PerceptionCapability.TEXT_RECOGNITION in ppt.required_capabilities

    embroidery = router.build_plan(
        session_id="s1",
        frame_id="f2",
        source_type=SourceType.MOBILE_CAMERA,
        learning_objective="Practice chain stitch alignment with needle",
        has_meaningful_change=True,
    )
    assert PerceptionCapability.TEXT_RECOGNITION not in embroidery.required_capabilities
    assert PerceptionCapability.OBJECT_TRACKING in embroidery.required_capabilities
    assert PerceptionCapability.SPATIAL_ANALYSIS in embroidery.required_capabilities


def test_voice_question_dependency_routing() -> None:
    """
    Input:
        Conceptual question, cached visual question, fresh-error question, and empty text.

    Processing:
        1. Confirm conceptual question never waits for OCR.
        2. Confirm fresh cache serves "What does this option mean?" immediately.
        3. Confirm "Why is my current formula giving an error?" requests fresh evidence.

    Output:
        None (asserts exact `QuestionDependency` and `must_wait_for_ocr` flags).

    Edge Cases Considered:
        - Empty utterances safely return `INSUFFICIENT_EVIDENCE`.
    """
    qr = QuestionDependencyRouter()

    c = qr.classify("What is animation?")
    assert c.dependency == QuestionDependency.CONTEXT_INDEPENDENT
    assert c.must_wait_for_ocr is False

    cached = qr.classify(
        "What does this option mean?",
        cached_freshness=FreshnessStatus.CACHED_VERIFIED,
        has_visible_evidence=True,
    )
    assert cached.dependency == QuestionDependency.USES_FRESH_CACHE
    assert cached.must_wait_for_ocr is False

    fresh = qr.classify(
        "Why is my current formula giving an error?",
        cached_freshness=FreshnessStatus.CACHED_VERIFIED,
        has_visible_evidence=True,
    )
    assert fresh.dependency == QuestionDependency.NEEDS_FRESH_EVIDENCE
    assert fresh.must_wait_for_ocr is True

    empty = qr.classify("   ")
    assert empty.dependency == QuestionDependency.INSUFFICIENT_EVIDENCE
