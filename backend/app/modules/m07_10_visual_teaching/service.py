"""Orchestration service uniting grounding, annotations, tracking, verification, and voice."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from backend.app.modules.m07_9_perception.schemas import BoundingBox, OCRRegionState
from backend.app.modules.m07_10_visual_teaching.annotation import (
    AnnotationLifecycleManager,
    AnnotationPlanner,
)
from backend.app.modules.m07_10_visual_teaching.enums import (
    ActionLifecycleStatus,
    AnnotationLifecycleState,
    GroundingOutcome,
    ProgressionDecision,
    VisualTeachingEventType,
)
from backend.app.modules.m07_10_visual_teaching.grounding import VisualGroundingEngine
from backend.app.modules.m07_10_visual_teaching.progression import (
    AutomaticProgressionController,
)
from backend.app.modules.m07_10_visual_teaching.schemas import (
    AnnotationSpecification,
    AnnotationTrackingState,
    GroundingResult,
    MultimodalTeachingResponse,
    TeachingActionVerificationResult,
    TeachingStepSpec,
    VisualTeachingEvent,
)
from backend.app.modules.m07_10_visual_teaching.synchronization import (
    MultimodalResponseBuilder,
)
from backend.app.modules.m07_10_visual_teaching.tracking import TemplateAnnotationTracker
from backend.app.modules.m07_10_visual_teaching.verification import ClosedLoopActionVerifier


class VisualTeachingService:
    """Closed-loop visual teacher operating automatically over screen and camera streams."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Instantiate grounding, planning, lifecycle, tracking, verification,
               progression, and voice-synchronization components.

        Output:
            None.

        Edge Cases Considered:
            - Skill-agnostic: lessons supply `TeachingStepSpec` objects without hardcoded UI.
        """
        self.grounder = VisualGroundingEngine()
        self.planner = AnnotationPlanner()
        self.lifecycle = AnnotationLifecycleManager()
        self.tracker = TemplateAnnotationTracker()
        self.verifier = ClosedLoopActionVerifier()
        self.progression = AutomaticProgressionController()
        self.sync = MultimodalResponseBuilder()
        self._lock = threading.Lock()
        self._steps: dict[str, list[TeachingStepSpec]] = {}
        self._events: dict[str, list[VisualTeachingEvent]] = {}
        self._seq: dict[str, int] = {}

    def _emit(
        self,
        session_id: str,
        event_type: VisualTeachingEventType,
        step_id: str = "",
        annotation_id: str = "",
        source_id: str = "default_source",
        source_generation: int = 1,
        payload: dict[str, Any] | None = None,
    ) -> VisualTeachingEvent:
        """
        Input:
            session_id (str):
                Active learner session ID.
            event_type (VisualTeachingEventType):
                Event name to record.
            step_id (str):
                Current step ID.
            annotation_id (str):
                Related annotation ID, if any.
            source_id (str):
                Capture source ID.
            source_generation (int):
                Active source generation.
            payload (dict[str, Any] | None):
                Structured event payload.

        Processing:
            1. Assign monotonic sequence number and append event to bounded per-session ring.

        Output:
            VisualTeachingEvent:
                Recorded event instance.

        Edge Cases Considered:
            - Bounds retained history to last 200 events per session.
        """
        with self._lock:
            seq = self._seq.get(session_id, 0) + 1
            self._seq[session_id] = seq
            evt = VisualTeachingEvent(
                event_type=event_type,
                session_id=session_id,
                source_id=source_id,
                source_generation=source_generation,
                step_id=step_id,
                annotation_id=annotation_id,
                sequence_number=seq,
                payload=payload or {},
            )
            ring = self._events.setdefault(session_id, [])
            ring.append(evt)
            if len(ring) > 200:
                del ring[:-200]
            return evt

    def register_lesson_steps(
        self,
        session_id: str,
        steps: list[TeachingStepSpec],
    ) -> TeachingStepSpec | None:
        """
        Input:
            session_id (str):
                Active learner session ID.
            steps (list[TeachingStepSpec]):
                Ordered skill-agnostic practical steps for this session.

        Processing:
            1. Reset prior progression and active annotations for the session.
            2. Store new step list and return the initial step.

        Output:
            TeachingStepSpec | None:
                First active step, or None if `steps` is empty.

        Edge Cases Considered:
            - Safe to replace lessons cleanly between tasks.
        """
        self.progression.reset_session(session_id)
        self.lifecycle.remove_all_for_source_change(session_id)
        with self._lock:
            self._steps[session_id] = list(steps)
        first = steps[0] if steps else None
        if first is not None:
            self._emit(session_id, VisualTeachingEventType.LEARNING_STEP_ACTIVATED, first.step_id)
        return first

    def ground_and_annotate_current_step(
        self,
        session_id: str,
        source_id: str,
        source_generation: int,
        frame_id: str,
        regions: list[OCRRegionState],
        language: str = "hi-IN",
        prefer_top_region: bool = True,
    ) -> tuple[GroundingResult | None, MultimodalTeachingResponse]:
        """
        Input:
            session_id (str):
                Active learner session ID.
            source_id (str):
                Current capture source ID.
            source_generation (int):
                Current source generation.
            frame_id (str):
                Frame ID providing `regions`.
            regions (list[OCRRegionState]):
                Real observed OCR regions from the current frame.
            language (str):
                Preferred instruction language code.
            prefer_top_region (bool):
                Prefer toolbar/header match when identical labels appear in slide body.

        Processing:
            1. Retrieve active step from `progression`.
            2. Ground target strictly against `regions` (never hardcoded coordinates).
            3. Build and register annotation when `GROUNDED`; otherwise emit honest
               clarification response without fabricating coordinates.

        Output:
            tuple[GroundingResult | None, MultimodalTeachingResponse]:
                Grounding outcome and synchronized teaching response.

        Edge Cases Considered:
            - Returns `COMPLETE_TASK` when no steps remain.
            - Never registers an annotation when target is `TARGET_NOT_VISIBLE` or `AMBIGUOUS`.
        """
        steps = self._steps.get(session_id, [])
        step = self.progression.current_step(session_id, steps)
        if step is None:
            return None, self.sync.build_response(
                session_id=session_id,
                step_id="",
                decision=ProgressionDecision.COMPLETE_TASK,
                spoken_text="Shabash! Aapne saare steps complete kar liye hain.",
                language=language,
            )

        grounding = self.grounder.ground_from_ocr_regions(
            session_id=session_id,
            source_id=source_id,
            source_generation=source_generation,
            frame_id=frame_id,
            step_id=step.step_id,
            target_description=step.target_description,
            target_keywords=step.target_keywords,
            regions=regions,
            prefer_top_region=prefer_top_region,
        )

        if grounding.visibility_status != GroundingOutcome.GROUNDED:
            self._emit(
                session_id,
                VisualTeachingEventType.TARGET_GROUNDING_FAILED,
                step_id=step.step_id,
                source_id=source_id,
                source_generation=source_generation,
                payload={"status": grounding.visibility_status.value},
            )
            return grounding, self.sync.build_response(
                session_id=session_id,
                step_id=step.step_id,
                decision=ProgressionDecision.REQUEST_BETTER_VIEW,
                spoken_text=f"'{step.target_description}' screen par saaf nahi dikh raha hai.",
                language=language,
                evidence_references=grounding.evidence_references,
            )

        ann = self.planner.plan_instruction_annotation(step, grounding, language=language)
        shown: list[AnnotationSpecification] = []
        if ann is not None:
            self.lifecycle.register(ann)
            shown.append(ann)
            self._emit(
                session_id,
                VisualTeachingEventType.ANNOTATION_CREATED,
                step_id=step.step_id,
                annotation_id=ann.annotation_id,
                source_id=source_id,
                source_generation=source_generation,
            )
        return grounding, self.sync.build_response(
            session_id=session_id,
            step_id=step.step_id,
            decision=ProgressionDecision.GENERATE_NEXT_ANNOTATION,
            spoken_text=step.instruction_text,
            language=language,
            annotations_to_show=shown,
            evidence_references=grounding.evidence_references,
        )

    def evaluate_action_and_progress(
        self,
        session_id: str,
        source_id: str,
        source_generation: int,
        frame_id: str,
        observed_features: dict[str, Any],
        action_lifecycle: ActionLifecycleStatus,
        next_frame_regions: list[OCRRegionState] | None = None,
        wrong_box: BoundingBox | None = None,
        language: str = "hi-IN",
    ) -> tuple[TeachingActionVerificationResult | None, MultimodalTeachingResponse]:
        """
        Input:
            session_id (str):
                Active learner session ID.
            source_id (str):
                Active source ID.
            source_generation (int):
                Active source generation.
            frame_id (str):
                Observed frame identifier.
            observed_features (dict[str, Any]):
                Actual observed state values (never copied from `expected_state`).
            action_lifecycle (ActionLifecycleStatus):
                Temporal lifecycle status of learner action.
            next_frame_regions (list[OCRRegionState] | None):
                Optional OCR regions for grounding next or corrective annotation immediately.
            wrong_box (BoundingBox | None):
                Optional localized error region.
            language (str):
                Preferred response language.

        Processing:
            1. Verify active step via `ClosedLoopActionVerifier`.
            2. Feed verdict into idempotent `AutomaticProgressionController`.
            3. On advance: remove completed annotation(s) and automatically ground next step.
            4. On incorrect: emit localized corrective annotations without advancing.
            5. On in-progress / uncertain: keep observing without premature interruption.

        Output:
            tuple[TeachingActionVerificationResult | None, MultimodalTeachingResponse]:
                Verification verdict and synchronized multimodal response.

        Edge Cases Considered:
            - Never advances on `IN_PROGRESS`, `UNCERTAIN`, or duplicate verifications.
        """
        steps = self._steps.get(session_id, [])
        curr_step = self.progression.current_step(session_id, steps)
        if curr_step is None:
            return None, self.sync.build_response(
                session_id=session_id,
                step_id="",
                decision=ProgressionDecision.COMPLETE_TASK,
                spoken_text="Task pehle hi complete ho chuka hai.",
                language=language,
            )

        active_anns = self.lifecycle.list_active(session_id)
        primary_ann_id = active_anns[0].annotation_id if active_anns else ""

        verification = self.verifier.verify_step(
            session_id=session_id,
            step=curr_step,
            observed_features=observed_features,
            action_lifecycle=action_lifecycle,
            annotation_id=primary_ann_id,
            error_localization=wrong_box,
            observed_state_ids=[f"frame:{frame_id}"],
        )
        decision, target_step, advanced = self.progression.decide(session_id, steps, verification)
        self._emit(
            session_id,
            VisualTeachingEventType.VERIFICATION_COMPLETED,
            step_id=curr_step.step_id,
            annotation_id=primary_ann_id,
            source_id=source_id,
            source_generation=source_generation,
            payload={"status": verification.verification_status.value, "advanced": advanced},
        )

        removed_ids: list[str] = []
        shown_anns: list[AnnotationSpecification] = []
        spoken = ""

        if advanced:
            for ann in active_anns:
                self.lifecycle.transition(
                    session_id, ann.annotation_id, AnnotationLifecycleState.COMPLETED
                )
                self.tracker.remove(ann.annotation_id)
                removed_ids.append(ann.annotation_id)
            self._emit(
                session_id,
                VisualTeachingEventType.STEP_COMPLETED,
                step_id=curr_step.step_id,
                source_id=source_id,
                source_generation=source_generation,
            )
            if target_step is None:
                spoken = "Bahut badhiya! Saare steps complete ho gaye hain."
            else:
                spoken = f"Bahut badhiya! Ab: {target_step.instruction_text}"
                if next_frame_regions:
                    g = self.grounder.ground_from_ocr_regions(
                        session_id=session_id,
                        source_id=source_id,
                        source_generation=source_generation,
                        frame_id=frame_id,
                        step_id=target_step.step_id,
                        target_description=target_step.target_description,
                        target_keywords=target_step.target_keywords,
                        regions=next_frame_regions,
                        prefer_top_region=True,
                    )
                    next_ann = self.planner.plan_instruction_annotation(
                        target_step, g, language=language
                    )
                    if next_ann is not None:
                        self.lifecycle.register(next_ann)
                        shown_anns.append(next_ann)
        elif decision == ProgressionDecision.GENERATE_CORRECTIVE_ANNOTATION:
            correct_g = None
            if next_frame_regions:
                correct_g = self.grounder.ground_from_ocr_regions(
                    session_id=session_id,
                    source_id=source_id,
                    source_generation=source_generation,
                    frame_id=frame_id,
                    step_id=curr_step.step_id,
                    target_description=curr_step.target_description,
                    target_keywords=curr_step.target_keywords,
                    regions=next_frame_regions,
                    prefer_top_region=True,
                )
            msg = (
                verification.detected_mistakes[0]
                if verification.detected_mistakes
                else f"Kripya '{curr_step.target_description}' par dhyan dein."
            )
            shown_anns = self.planner.plan_corrective_annotations(
                curr_step, wrong_box, correct_g, msg, language=language
            )
            for ann in shown_anns:
                self.lifecycle.register(ann)
            spoken = msg
            self._emit(
                session_id,
                VisualTeachingEventType.CORRECTIVE_GUIDANCE_REQUIRED,
                step_id=curr_step.step_id,
                source_id=source_id,
                source_generation=source_generation,
            )

        return verification, self.sync.build_response(
            session_id=session_id,
            step_id=target_step.step_id if target_step else curr_step.step_id,
            decision=decision,
            spoken_text=spoken,
            language=language,
            annotations_to_show=shown_anns,
            annotations_to_remove=removed_ids,
            evidence_references=verification.evidence_references,
        )

    def handle_source_change_or_revoke(self, session_id: str) -> list[str]:
        """
        Input:
            session_id (str):
                Session whose capture source switched or permission was revoked.

        Processing:
            1. Remove all active annotations and trackers immediately.
            2. Emit `CAPTURE_SOURCE_CHANGED` event.

        Output:
            list[str]:
                Removed annotation IDs so desktop/camera renderers clear overlays instantly.

        Edge Cases Considered:
            - Does not advance the lesson when annotations are removed due to revocation.
        """
        removed = self.lifecycle.remove_all_for_source_change(session_id)
        for aid in removed:
            self.tracker.remove(aid)
        self._emit(
            session_id,
            VisualTeachingEventType.CAPTURE_SOURCE_CHANGED,
            payload={"removed_annotations": removed},
        )
        return removed

    def update_tracking(
        self,
        annotation_id: str,
        source_id: str,
        source_generation: int,
        frame_id: str,
        frame: np.ndarray,
    ) -> AnnotationTrackingState | None:
        """
        Input:
            annotation_id (str):
                Tracked annotation ID.
            source_id (str):
                Current source ID.
            source_generation (int):
                Current source generation.
            frame_id (str):
                Current frame ID.
            frame (np.ndarray):
                Latest RGB/grayscale frame.

        Processing:
            1. Delegate lightweight template tracking update without triggering speech.

        Output:
            AnnotationTrackingState | None:
                Updated tracking state or None if unregistered.

        Edge Cases Considered:
            - Tracking updates never emit voice prompts.
        """
        return self.tracker.update(annotation_id, source_id, source_generation, frame_id, frame)

    def recent_events(self, session_id: str) -> list[VisualTeachingEvent]:
        """
        Input:
            session_id (str):
                Learner session ID.

        Processing:
            1. Return copy of bounded event log.

        Output:
            list[VisualTeachingEvent]:
                Ordered session events.

        Edge Cases Considered:
            - Returns empty list for unseen sessions.
        """
        with self._lock:
            return list(self._events.get(session_id, []))
