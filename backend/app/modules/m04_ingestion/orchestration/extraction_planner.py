"""Deterministic dynamic extraction planner and capability validator."""

from __future__ import annotations

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m03_resources.enums import ProcessingStrategy, ResourceType
from backend.app.modules.m03_resources.schemas import VideoProcessingInput
from backend.app.modules.m04_ingestion.config import IngestionConfig
from backend.app.modules.m04_ingestion.orchestration.capability_registry import (
    CapabilityInfo,
    build_capability_registry,
)
from backend.app.modules.m04_ingestion.orchestration.modality_router import route_resource_modality
from backend.app.modules.m04_ingestion.schemas import ExtractionPlan


def generate_extraction_plan(
    manifest: VideoProcessingInput,
    config: IngestionConfig,
    registry: dict[str, CapabilityInfo] | None = None,
) -> ExtractionPlan:
    """
    Input:
        manifest (VideoProcessingInput):
            Resource manifest from Module 3 describing type, media, and strategy.
        config (IngestionConfig):
            Module 4 runtime configuration flags.
        registry (dict[str, CapabilityInfo] | None):
            Optional pre-built capability registry.

    Processing:
        1. Resolve resource modality route via `route_resource_modality()`.
        2. Select required, optional, and disabled operations based on modality
           and config flags (avoiding running every heavy model on every resource).
        3. Record unavailable capabilities honestly in `unsupported_capabilities`.
        4. Select frame sampling strategy from Module 3's processing strategy.

    Output:
        ExtractionPlan:
            Validated plan ready for pipeline execution.

    Edge Cases Considered:
        - Text/PDF documents never run YOLO or MediaPipe by default.
        - Transcript-only YouTube skips frame extraction and notes visual unavailability.
    """
    caps = registry if registry is not None else build_capability_registry()
    route = route_resource_modality(manifest)

    required: list[str] = []
    optional: list[str] = []
    disabled: list[str] = []
    expected: list[str] = []
    sampling = "none"

    if route == "text":
        op = (
            "markdown_extraction"
            if manifest.resource_type == ResourceType.MARKDOWN
            else "text_extraction"
        )
        required = [op]
        disabled = ["object_detection", "hand_landmarks", "pose_landmarks", "segmentation"]
        expected = ["structured_text", "candidate_procedural_steps"]
    elif route == "document":
        required = ["pdf_text_extraction"]
        optional = ["ocr"] if config.enable_ocr else []
        disabled = ["object_detection", "hand_landmarks", "pose_landmarks"]
        expected = ["page_text", "tables", "candidate_procedural_steps"]
    elif route == "image":
        required = ["image_preprocessing"]
        if config.enable_ocr:
            required.append("ocr")
        if config.enable_vision_analyzer:
            required.append("visual_description")
        if config.enable_optional_yolo:
            optional.append("object_detection")
        if config.enable_optional_mediapipe:
            optional.append("hand_landmarks")
        if config.enable_optional_segmentation:
            optional.append("segmentation")
        expected = ["visible_text", "visual_description", "spatial_features"]
    elif route == "audio":
        required = ["audio_transcription"]
        disabled = ["reference_frame_extraction", "object_detection", "hand_landmarks"]
        expected = ["timestamped_transcript"]
    elif route == "video":
        if manifest.requires_speech_to_text:
            required.extend(["audio_extraction", "audio_transcription"])
        required.append("reference_frame_extraction")
        if config.enable_ocr:
            optional.append("screen_ocr")
        if config.enable_vision_analyzer:
            optional.append("visual_description")
        if config.enable_optional_yolo:
            optional.append("object_detection")
        if config.enable_optional_mediapipe:
            optional.append("hand_landmarks")
        optional.extend(["spatial_feature_extraction", "temporal_feature_extraction"])
        sampling = (
            "dense_adaptive"
            if manifest.processing_strategy == ProcessingStrategy.DENSE_ADAPTIVE_MULTIMODAL
            else "adaptive"
        )
        expected = ["timestamped_instructions", "reference_frames", "aligned_evidence"]
    elif route == "transcript_only":
        required = ["temporal_feature_extraction"]
        disabled = ["reference_frame_extraction", "object_detection", "hand_landmarks"]
        expected = ["timestamped_instructions"]
    elif route == "website":
        required = ["website_extraction"]
        disabled = ["object_detection", "hand_landmarks", "pose_landmarks"]
        expected = ["article_text", "headings", "candidate_procedural_steps"]

    selected_providers: dict[str, str] = {}
    unsupported: list[str] = []
    for op in required + optional:
        info = caps.get(op)
        if info is None or not info.available:
            unsupported.append(op)
        else:
            selected_providers[op] = info.provider

    return ExtractionPlan(
        resource_domain=route,
        required_operations=required,
        optional_operations=optional,
        disabled_operations=disabled,
        selected_providers=selected_providers,
        expected_evidence=expected,
        frame_sampling_strategy=sampling,
        unsupported_capabilities=unsupported,
    )


def validate_extraction_plan(
    plan: ExtractionPlan,
    registry: dict[str, CapabilityInfo] | None = None,
) -> ExtractionPlan:
    """
    Input:
        plan (ExtractionPlan):
            Candidate extraction plan (deterministic or LLM-generated).
        registry (dict[str, CapabilityInfo] | None):
            Authoritative capability registry.

    Processing:
        1. Ensure every listed required or optional operation exists in the registry.
        2. Raise ValidationError if any arbitrary unknown tool name is present.

    Output:
        ExtractionPlan:
            Validated ExtractionPlan safe for execution.

    Edge Cases Considered:
        - Prevents arbitrary tool execution from future LLM-generated plans.
    """
    caps = registry if registry is not None else build_capability_registry()
    for op in plan.required_operations + plan.optional_operations:
        if op not in caps:
            raise ValidationError(
                message=f"Extraction plan references unknown capability: '{op}'.",
                details={"capability": op},
            )
    return plan
