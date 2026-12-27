"""Universal annotation planner and managed lifecycle repository."""

from __future__ import annotations

import threading
import time

from backend.app.modules.m07_9_perception.schemas import BoundingBox
from backend.app.modules.m07_10_visual_teaching.enums import (
    AnnotationLifecycleState,
    AnnotationType,
    GroundingOutcome,
)
from backend.app.modules.m07_10_visual_teaching.schemas import (
    AnnotationSpecification,
    GroundingResult,
    Point2D,
    TeachingStepSpec,
)

# Accessible visual styling: always combines stroke dash/icon label, never color alone!
_DEFAULT_STYLES: dict[AnnotationType, dict[str, object]] = {
    AnnotationType.HIGHLIGHT: {
        "stroke": "#38bdf8",
        "fill": "rgba(56, 189, 248, 0.16)",
        "strokeWidth": 3,
        "strokeDash": "none",
        "badgeLabel": "TARGET",
    },
    AnnotationType.ERROR_REGION: {
        "stroke": "#fb7185",
        "fill": "rgba(251, 113, 133, 0.18)",
        "strokeWidth": 3,
        "strokeDash": "8 4",
        "badgeLabel": "CHECK",
    },
    AnnotationType.CORRECT_REGION: {
        "stroke": "#34d399",
        "fill": "rgba(52, 211, 153, 0.16)",
        "strokeWidth": 3,
        "strokeDash": "none",
        "badgeLabel": "DONE",
    },
    AnnotationType.GUIDANCE_PATH: {
        "stroke": "#fbbf24",
        "fill": "none",
        "strokeWidth": 3,
        "strokeDash": "10 6",
        "badgeLabel": "GUIDE",
    },
    AnnotationType.ARROW: {
        "stroke": "#38bdf8",
        "fill": "none",
        "strokeWidth": 3,
        "strokeDash": "none",
        "badgeLabel": "CLICK",
    },
}


class AnnotationPlanner:
    """Deterministically chooses accessible annotation primitives for grounded targets."""

    def plan_instruction_annotation(
        self,
        step: TeachingStepSpec,
        grounding: GroundingResult,
        language: str = "hi-IN",
    ) -> AnnotationSpecification | None:
        """
        Input:
            step (TeachingStepSpec):
                Active practical learning step.
            grounding (GroundingResult):
                Actual grounded target coordinates from the current observation.
            language (str):
                Preferred display language code for labels.

        Processing:
            1. Return None if target is not reliably `GROUNDED` (never fabricate boxes).
            2. Select annotation type from explicit step hint, path hint, or default `HIGHLIGHT`.
            3. Build anchor point and accessible style metadata.

        Output:
            AnnotationSpecification | None:
                Ready-to-render specification or None when grounding failed.

        Edge Cases Considered:
            - Refuses to create misleading overlays when grounding is `AMBIGUOUS` or missing.
        """
        if grounding.visibility_status != GroundingOutcome.GROUNDED or (
            grounding.bounding_box is None and not step.guidance_path_hint
        ):
            return None

        if step.preferred_annotation_type is not None:
            ann_type = step.preferred_annotation_type
        elif step.guidance_path_hint:
            ann_type = AnnotationType.GUIDANCE_PATH
        else:
            ann_type = AnnotationType.HIGHLIGHT

        anchors: list[Point2D] = []
        if grounding.bounding_box is not None:
            cx = (grounding.bounding_box.x1 + grounding.bounding_box.x2) / 2.0
            cy = (grounding.bounding_box.y1 + grounding.bounding_box.y2) / 2.0
            anchors.append(Point2D(x=cx, y=cy))

        style = dict(_DEFAULT_STYLES.get(ann_type, _DEFAULT_STYLES[AnnotationType.HIGHLIGHT]))
        return AnnotationSpecification(
            session_id=grounding.session_id,
            source_id=grounding.source_id,
            source_generation=grounding.source_generation,
            frame_id=grounding.frame_id,
            lesson_id=step.lesson_id,
            task_id=step.task_id,
            step_id=step.step_id,
            target_grounding_id=grounding.grounding_id,
            target_entity_id=grounding.target_entity_id,
            annotation_type=ann_type,
            bounding_box=grounding.bounding_box,
            anchor_points=anchors,
            path_points=step.guidance_path_hint,
            coordinate_system=grounding.coordinate_system,
            instruction_text=step.instruction_text,
            language=language,
            visual_style=style,
            lifecycle_state=AnnotationLifecycleState.GROUNDED,
            completion_conditions=[f"verify:{k}" for k in step.expected_state],
            removal_conditions=[
                "VERIFIED_CORRECT",
                "SOURCE_CHANGED",
                "TARGET_LOST",
                "PERMISSION_REVOKED",
                "STEP_CHANGED",
            ],
            verification_requirements=dict(step.expected_state),
            evidence_references=list(grounding.evidence_references),
            confidence=grounding.confidence,
            limitations=list(grounding.limitations),
        )

    def plan_corrective_annotations(
        self,
        step: TeachingStepSpec,
        wrong_box: BoundingBox | None,
        correct_grounding: GroundingResult | None,
        feedback_text: str,
        language: str = "hi-IN",
    ) -> list[AnnotationSpecification]:
        """
        Input:
            step (TeachingStepSpec):
                Active practical learning step.
            wrong_box (BoundingBox | None):
                Optional localized error region where the learner made a mistake.
            correct_grounding (GroundingResult | None):
                Optional grounded location of the correct target.
            feedback_text (str):
                Short corrective guidance string in the learner's native language.
            language (str):
                Language code for label text.

        Processing:
            1. Add an accessible dashed `ERROR_REGION` annotation if `wrong_box` is known.
            2. Add a `HIGHLIGHT` (plus arrow anchor) on the actual correct target if grounded.

        Output:
            list[AnnotationSpecification]:
                Ordered list of corrective annotations.

        Edge Cases Considered:
            - Omits `ERROR_REGION` or `HIGHLIGHT` safely when localization is unavailable.
        """
        session_id = correct_grounding.session_id if correct_grounding else "unknown"
        source_id = correct_grounding.source_id if correct_grounding else "default_source"
        gen = correct_grounding.source_generation if correct_grounding else 1
        anns: list[AnnotationSpecification] = []
        if wrong_box is not None:
            anns.append(
                AnnotationSpecification(
                    session_id=session_id,
                    source_id=source_id,
                    source_generation=gen,
                    step_id=step.step_id,
                    annotation_type=AnnotationType.ERROR_REGION,
                    bounding_box=wrong_box,
                    instruction_text=feedback_text,
                    language=language,
                    visual_style=dict(_DEFAULT_STYLES[AnnotationType.ERROR_REGION]),
                    lifecycle_state=AnnotationLifecycleState.INCORRECT,
                    removal_conditions=["CORRECTED", "SOURCE_CHANGED", "STEP_CHANGED"],
                )
            )
        if (
            correct_grounding is not None
            and correct_grounding.visibility_status == GroundingOutcome.GROUNDED
            and correct_grounding.bounding_box is not None
        ):
            anns.append(
                AnnotationSpecification(
                    session_id=correct_grounding.session_id,
                    source_id=correct_grounding.source_id,
                    source_generation=correct_grounding.source_generation,
                    frame_id=correct_grounding.frame_id,
                    step_id=step.step_id,
                    target_grounding_id=correct_grounding.grounding_id,
                    annotation_type=AnnotationType.HIGHLIGHT,
                    bounding_box=correct_grounding.bounding_box,
                    instruction_text=feedback_text,
                    language=language,
                    visual_style=dict(_DEFAULT_STYLES[AnnotationType.HIGHLIGHT]),
                    lifecycle_state=AnnotationLifecycleState.GROUNDED,
                    removal_conditions=["CORRECTED", "SOURCE_CHANGED", "STEP_CHANGED"],
                    evidence_references=list(correct_grounding.evidence_references),
                    confidence=correct_grounding.confidence,
                )
            )
        return anns


class AnnotationLifecycleManager:
    """Thread-safe store tracking active annotations, transitions, and automatic cleanup."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize per-session annotation store.

        Output:
            None.

        Edge Cases Considered:
            - Strictly isolates active annotations per learner session.
        """
        self._lock = threading.Lock()
        self._active: dict[str, dict[str, AnnotationSpecification]] = {}

    def register(self, annotation: AnnotationSpecification) -> AnnotationSpecification:
        """
        Input:
            annotation (AnnotationSpecification):
                Newly grounded annotation to track.

        Processing:
            1. Store annotation under its session dictionary.

        Output:
            AnnotationSpecification:
                Registered annotation copy.

        Edge Cases Considered:
            - Replaces prior entry if same `annotation_id` is registered again.
        """
        with self._lock:
            self._active.setdefault(annotation.session_id, {})[annotation.annotation_id] = (
                annotation
            )
            return annotation.model_copy(deep=True)

    def transition(
        self,
        session_id: str,
        annotation_id: str,
        new_state: AnnotationLifecycleState,
    ) -> AnnotationSpecification | None:
        """
        Input:
            session_id (str):
                Learner session ID.
            annotation_id (str):
                Target annotation ID.
            new_state (AnnotationLifecycleState):
                Next lifecycle state.

        Processing:
            1. Update annotation lifecycle state in place.
            2. Remove from active store when entering terminal removal states.

        Output:
            AnnotationSpecification | None:
                Updated annotation snapshot, or None if not found.

        Edge Cases Considered:
            - Terminal states (`COMPLETED`, `SUPERSEDED`, `CANCELLED`, `INVALIDATED`,
              `EXPIRED`) cleanly remove the annotation so overlays stop displaying it.
        """
        terminal = {
            AnnotationLifecycleState.COMPLETED,
            AnnotationLifecycleState.SUPERSEDED,
            AnnotationLifecycleState.CANCELLED,
            AnnotationLifecycleState.INVALIDATED,
            AnnotationLifecycleState.EXPIRED,
        }
        with self._lock:
            store = self._active.get(session_id, {})
            ann = store.get(annotation_id)
            if ann is None:
                return None
            ann.lifecycle_state = new_state
            snap = ann.model_copy(deep=True)
            if new_state in terminal:
                store.pop(annotation_id, None)
            return snap

    def expire_stale(self, session_id: str, now_s: float | None = None) -> list[str]:
        """
        Input:
            session_id (str):
                Learner session ID.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Remove annotations whose `expires_at` timestamp has elapsed.

        Output:
            list[str]:
                IDs of removed expired annotations (does NOT advance lesson step).

        Edge Cases Considered:
            - Leaves annotations with `expires_at=None` untouched.
        """
        ts = time.time() if now_s is None else now_s
        removed: list[str] = []
        with self._lock:
            store = self._active.get(session_id, {})
            for aid, ann in list(store.items()):
                if ann.expires_at is not None and ts >= ann.expires_at:
                    store.pop(aid, None)
                    removed.append(aid)
        return removed

    def remove_all_for_source_change(self, session_id: str) -> list[str]:
        """
        Input:
            session_id (str):
                Learner session ID whose capture source changed or permission was revoked.

        Processing:
            1. Clear all active annotations for `session_id`.

        Output:
            list[str]:
                IDs of removed annotations so renderers can hide them immediately.

        Edge Cases Considered:
            - Safe and idempotent on empty sessions.
        """
        with self._lock:
            store = self._active.pop(session_id, {})
            return list(store.keys())

    def list_active(self, session_id: str) -> list[AnnotationSpecification]:
        """
        Input:
            session_id (str):
                Learner session ID.

        Processing:
            1. Return deep copies of all currently active annotations.

        Output:
            list[AnnotationSpecification]:
                Active annotations to display.

        Edge Cases Considered:
            - Returns empty list cleanly when session has no active annotations.
        """
        with self._lock:
            return [a.model_copy(deep=True) for a in self._active.get(session_id, {}).values()]
