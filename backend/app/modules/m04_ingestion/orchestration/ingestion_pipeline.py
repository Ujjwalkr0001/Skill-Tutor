"""Main Module 4 multimodal ingestion orchestration pipeline."""

from __future__ import annotations

import json
import time
import uuid

from backend.app.modules.m03_resources.schemas import NormalizedTranscript, VideoProcessingInput
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m04_ingestion.config import IngestionConfig
from backend.app.modules.m04_ingestion.enums import (
    CalibrationStatus,
    ConfidenceType,
    EvidenceModality,
    FeatureType,
    IngestionOutcomeStatus,
)
from backend.app.modules.m04_ingestion.evidence.evidence_aligner import (
    align_transcript_with_frames,
)
from backend.app.modules.m04_ingestion.evidence.procedural_candidate_extractor import (
    extract_procedural_candidates,
)
from backend.app.modules.m04_ingestion.evidence.quality_analyzer import build_source_artifact
from backend.app.modules.m04_ingestion.extractors.text_extractor import (
    extract_markdown_structure,
    extract_plain_text,
)
from backend.app.modules.m04_ingestion.extractors.video_extractor import (
    sample_reference_frames,
)
from backend.app.modules.m04_ingestion.orchestration.extraction_planner import (
    generate_extraction_plan,
    validate_extraction_plan,
)
from backend.app.modules.m04_ingestion.perception.image_utils import (
    evaluate_image_quality,
)
from backend.app.modules.m04_ingestion.schemas import (
    AlignedEvidenceGroup,
    IngestionResult,
    ProceduralCandidate,
    ReferenceFeatureState,
    ReferenceFrame,
    SourceArtifact,
)


class IngestionPipelineOutput:
    """In-memory bundle containing all extracted outputs from a single pipeline run."""

    def __init__(
        self,
        result: IngestionResult,
        artifacts: list[SourceArtifact],
        reference_frames: list[ReferenceFrame],
        feature_states: list[ReferenceFeatureState],
        evidence_groups: list[AlignedEvidenceGroup],
        procedural_candidates: list[ProceduralCandidate],
    ) -> None:
        """
        Input:
            result (IngestionResult):
                Summary outcome and timing metrics.
            artifacts (list[SourceArtifact]):
                Normalized extracted evidence artifacts.
            reference_frames (list[ReferenceFrame]):
                Selected video reference frames.
            feature_states (list[ReferenceFeatureState]):
                Reusable reference feature state objects.
            evidence_groups (list[AlignedEvidenceGroup]):
                Timestamp- or page-aligned multimodal groups.
            procedural_candidates (list[ProceduralCandidate]):
                Unvalidated candidate procedural steps and warnings.

        Processing:
            1. Store all extracted collections on the bundle instance.

        Output:
            None: Initializes IngestionPipelineOutput.

        Edge Cases Considered:
            - Keeps collections explicit and typed for repository persistence and tests.
        """
        self.result = result
        self.artifacts = artifacts
        self.reference_frames = reference_frames
        self.feature_states = feature_states
        self.evidence_groups = evidence_groups
        self.procedural_candidates = procedural_candidates


def execute_ingestion_pipeline(
    manifest: VideoProcessingInput,
    storage: LocalStorageProvider,
    config: IngestionConfig | None = None,
    job_id: uuid.UUID | None = None,
) -> IngestionPipelineOutput:
    """
    Input:
        manifest (VideoProcessingInput):
            Unified Module 3 resource handoff manifest.
        storage (LocalStorageProvider):
            Storage provider used to read raw resources and write sampled frames.
        config (IngestionConfig | None):
            Optional runtime ingestion configuration (defaults to `IngestionConfig()`).
        job_id (uuid.UUID | None):
            Optional associated Module 3 ingestion job ID.

    Processing:
        1. Generate and validate an `ExtractionPlan` from `manifest`.
        2. Dispatch extraction by modality:
           - `text`: extract plain-text paragraphs or Markdown structure.
           - `image`: evaluate image quality and preserve image reference artifact.
           - `video`: load normalized transcript (if present), sample deduplicated
             reference frames via FFmpeg (if available), and align timestamps.
           - `transcript_only`: load normalized transcript and record missing visuals.
           - `document`/`audio`/`website`: record explicit honest status when optional
             heavy extractors (e.g., PyMuPDF, live STT, live HTTP fetcher) are absent.
        3. Build reusable `ReferenceFeatureState` objects for frames/visuals.
        4. Extract unvalidated `ProceduralCandidate` items from textual artifacts.
        5. Compute honest `IngestionOutcomeStatus` and per-stage timings.

    Output:
        IngestionPipelineOutput:
            Complete extracted bundle and `IngestionResult` summary.

    Edge Cases Considered:
        - Never fabricates visual observations for transcript-only or audio-only resources.
        - Explicitly reports unsupported optional capabilities (`pymupdf`, `yolo`, `mediapipe`).
    """
    cfg = config or IngestionConfig()
    start_total = time.perf_counter()
    timings: dict[str, float] = {}

    plan = validate_extraction_plan(generate_extraction_plan(manifest, cfg))
    artifacts: list[SourceArtifact] = []
    frames: list[ReferenceFrame] = []
    feature_states: list[ReferenceFeatureState] = []
    evidence_groups: list[AlignedEvidenceGroup] = []
    completed_ops: list[str] = []
    failed_ops: list[str] = []
    unsupported_ops: list[str] = list(plan.unsupported_capabilities)
    warnings: list[str] = list(manifest.known_limitations)

    route = plan.resource_domain

    if route == "text" and manifest.video_storage_key:
        t0 = time.perf_counter()
        raw_path = storage.resolve_path(manifest.video_storage_key)
        text = raw_path.read_text(encoding="utf-8", errors="replace")
        if "markdown_extraction" in plan.required_operations:
            md = extract_markdown_structure(text)
            for idx, step in enumerate(md["steps"], start=1):  # type: ignore[arg-type]
                artifacts.append(
                    build_source_artifact(
                        resource_id=manifest.resource_id,
                        resource_version_id=manifest.resource_version_id,
                        learner_id=manifest.learner_id,
                        goal_id=manifest.goal_id,
                        artifact_type="markdown_step",
                        modality=EvidenceModality.TEXT,
                        original_text=str(step),
                        source_locator=f"step:{idx}",
                        extraction_method="markdown_parser",
                        provider_name="builtin_markdown",
                        confidence_type=ConfidenceType.DETERMINISTIC,
                        processing_version=cfg.processing_version,
                    )
                )
            for idx, para in enumerate(md["paragraphs"], start=1):  # type: ignore[arg-type]
                artifacts.append(
                    build_source_artifact(
                        resource_id=manifest.resource_id,
                        resource_version_id=manifest.resource_version_id,
                        learner_id=manifest.learner_id,
                        goal_id=manifest.goal_id,
                        artifact_type="markdown_paragraph",
                        modality=EvidenceModality.TEXT,
                        original_text=str(para),
                        source_locator=f"paragraph:{idx}",
                        extraction_method="markdown_parser",
                        provider_name="builtin_markdown",
                        confidence_type=ConfidenceType.DETERMINISTIC,
                        processing_version=cfg.processing_version,
                    )
                )
            completed_ops.append("markdown_extraction")
        else:
            for block in extract_plain_text(text):
                artifacts.append(
                    build_source_artifact(
                        resource_id=manifest.resource_id,
                        resource_version_id=manifest.resource_version_id,
                        learner_id=manifest.learner_id,
                        goal_id=manifest.goal_id,
                        artifact_type="text_block",
                        modality=EvidenceModality.TEXT,
                        original_text=str(block["text"]),
                        source_locator=f"chars:{block['start_offset']}-{block['end_offset']}",
                        extraction_method="plain_text_parser",
                        provider_name="builtin_text",
                        confidence_type=ConfidenceType.DETERMINISTIC,
                        processing_version=cfg.processing_version,
                    )
                )
            completed_ops.append("text_extraction")
        timings["text_extraction_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    elif route == "image" and manifest.video_storage_key:
        t0 = time.perf_counter()
        img_path = storage.resolve_path(manifest.video_storage_key)
        quality = evaluate_image_quality(img_path, cfg.min_sharpness_score)
        warnings.extend(quality.limitations)
        if quality.is_corrupted:
            failed_ops.append("image_preprocessing")
        else:
            completed_ops.append("image_preprocessing")
            frame = ReferenceFrame(
                frame_id="img_0001",
                resource_version_id=manifest.resource_version_id,
                timestamp_ms=0,
                storage_key=manifest.video_storage_key,
                original_width=quality.width,
                original_height=quality.height,
                processed_width=quality.width,
                processed_height=quality.height,
                sampling_reason="static_image",
                quality_metadata=quality,
            )
            frames.append(frame)
            fstate = ReferenceFeatureState(
                feature_state_id=f"fs_{uuid.uuid4().hex[:12]}",
                resource_version_id=manifest.resource_version_id,
                frame_ids=[frame.frame_id],
                feature_type=FeatureType.VISUAL_SEMANTIC,
                coordinate_system="original_image_pixels",
                units="pixels",
                calibration_status=CalibrationStatus.UNCALIBRATED_PIXELS,
                provider_metadata={"quality": "pillow"},
                limitations=quality.limitations,
            )
            feature_states.append(fstate)
            artifacts.append(
                build_source_artifact(
                    resource_id=manifest.resource_id,
                    resource_version_id=manifest.resource_version_id,
                    learner_id=manifest.learner_id,
                    goal_id=manifest.goal_id,
                    artifact_type="reference_image",
                    modality=EvidenceModality.IMAGE,
                    visual_description=f"Decoded image {quality.width}x{quality.height}",
                    source_locator="image:0",
                    frame_ids=[frame.frame_id],
                    extraction_method="pillow_quality_inspection",
                    provider_name="pillow",
                    confidence_type=ConfidenceType.DETERMINISTIC,
                    limitations=quality.limitations,
                    processing_version=cfg.processing_version,
                )
            )
        timings["image_processing_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    elif route in ("video", "transcript_only"):
        transcript_artifacts: list[SourceArtifact] = []
        if manifest.transcript_available and manifest.transcript_storage_key:
            t0 = time.perf_counter()
            t_path = storage.resolve_path(manifest.transcript_storage_key)
            doc = NormalizedTranscript.model_validate(
                json.loads(t_path.read_text(encoding="utf-8"))
            )
            for seg in doc.segments:
                start_ms = int(round(seg.start_seconds * 1000))
                end_ms = int(round(seg.end_seconds * 1000)) if seg.end_seconds is not None else None
                art = build_source_artifact(
                    resource_id=manifest.resource_id,
                    resource_version_id=manifest.resource_version_id,
                    learner_id=manifest.learner_id,
                    goal_id=manifest.goal_id,
                    artifact_type="transcript_segment",
                    modality=EvidenceModality.AUDIO_TRANSCRIPT,
                    original_text=seg.text,
                    source_locator=f"ts:{start_ms}-{end_ms if end_ms is not None else start_ms}",
                    start_timestamp_ms=start_ms,
                    end_timestamp_ms=end_ms,
                    extraction_method="transcript_import",
                    provider_name=seg.source_type.value,
                    confidence_type=ConfidenceType.UNAVAILABLE,
                    processing_version=cfg.processing_version,
                )
                artifacts.append(art)
                transcript_artifacts.append(art)
            timings["transcript_load_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            completed_ops.append("transcript_load")

        if route == "video" and manifest.video_storage_key:
            t1 = time.perf_counter()
            vid_path = storage.resolve_path(manifest.video_storage_key)
            out_dir = (
                storage.root_dir
                / "processed"
                / str(manifest.learner_id)
                / str(manifest.goal_id)
                / str(manifest.resource_id)
                / str(manifest.resource_version_id)
                / "frames"
            )
            interval = (
                cfg.dense_sample_interval_seconds
                if plan.frame_sampling_strategy == "dense_adaptive"
                else cfg.fixed_sample_interval_seconds
            )
            frames = sample_reference_frames(
                video_path=vid_path,
                output_dir=out_dir,
                resource_version_id=manifest.resource_version_id,
                interval_seconds=interval,
                max_frames=cfg.max_reference_frames,
                timeout_seconds=cfg.ffmpeg_timeout_seconds,
            )
            if frames:
                completed_ops.append("reference_frame_extraction")
                feature_states.append(
                    ReferenceFeatureState(
                        feature_state_id=f"fs_{uuid.uuid4().hex[:12]}",
                        resource_version_id=manifest.resource_version_id,
                        frame_ids=[f.frame_id for f in frames],
                        feature_type=FeatureType.TEMPORAL,
                        temporal_measurements={
                            "sampled_frame_count": float(len(frames)),
                            "first_timestamp_ms": float(frames[0].timestamp_ms),
                            "last_timestamp_ms": float(frames[-1].timestamp_ms),
                        },
                        coordinate_system="original_image_pixels",
                        units="milliseconds",
                        calibration_status=CalibrationStatus.UNCALIBRATED_PIXELS,
                        provider_metadata={"frame_sampler": "ffmpeg"},
                    )
                )
            else:
                warnings.append("No reference frames could be extracted from video file.")
            timings["frame_extraction_ms"] = round((time.perf_counter() - t1) * 1000, 2)
        else:
            warnings.append("Visual evidence unavailable (transcript-only resource).")

        t2 = time.perf_counter()
        evidence_groups = align_transcript_with_frames(
            manifest.resource_version_id, transcript_artifacts, frames
        )
        timings["alignment_ms"] = round((time.perf_counter() - t2) * 1000, 2)
        completed_ops.append("evidence_alignment")

    elif route == "document":
        warnings.append("Native PDF extraction requires optional PyMuPDF/pypdf dependency.")
        unsupported_ops.append("pdf_text_extraction")
    elif route == "audio":
        warnings.append("Live Sarvam Saaras / local STT inference not invoked in offline pipeline.")
        unsupported_ops.append("audio_transcription")
    elif route == "website":
        warnings.append("Live website content fetching requires SSRF-validated fetcher adapter.")
        unsupported_ops.append("website_extraction")
    else:
        warnings.append(f"No ingestion handler available for route '{route}'.")

    t_cand = time.perf_counter()
    candidates = extract_procedural_candidates(manifest.resource_version_id, artifacts)
    timings["candidate_extraction_ms"] = round((time.perf_counter() - t_cand) * 1000, 2)

    if failed_ops and not completed_ops:
        outcome = IngestionOutcomeStatus.FAILED
    elif failed_ops or (unsupported_ops and completed_ops):
        outcome = IngestionOutcomeStatus.PARTIAL
    elif not completed_ops and unsupported_ops:
        outcome = IngestionOutcomeStatus.UNSUPPORTED
    else:
        outcome = IngestionOutcomeStatus.COMPLETED

    total_ms = round((time.perf_counter() - start_total) * 1000, 2)
    result = IngestionResult(
        resource_id=manifest.resource_id,
        resource_version_id=manifest.resource_version_id,
        job_id=job_id,
        processing_status=outcome,
        artifact_count=len(artifacts),
        reference_frame_count=len(frames),
        feature_state_count=len(feature_states),
        evidence_group_count=len(evidence_groups),
        procedural_candidate_count=len(candidates),
        completed_operations=completed_ops,
        failed_operations=failed_ops,
        unsupported_operations=sorted(set(unsupported_ops)),
        warnings=warnings,
        timings_ms=timings,
        processing_duration_ms=total_ms,
        processing_version=cfg.processing_version,
    )
    return IngestionPipelineOutput(
        result=result,
        artifacts=artifacts,
        reference_frames=frames,
        feature_states=feature_states,
        evidence_groups=evidence_groups,
        procedural_candidates=candidates,
    )
