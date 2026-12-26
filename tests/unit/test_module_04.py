"""Comprehensive unit and API tests for Module 4: Multimodal Ingestion & Evidence Extraction."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from backend.app.core.config import AppSettings
from backend.app.core.database import Base
from backend.app.core.exceptions import ValidationError
from backend.app.main import application_lifespan, create_application
from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    CaptionSourceType,
    IngestionStatus,
    ProcessingStrategy,
    ResourceType,
)
from backend.app.modules.m03_resources.schemas import (
    NormalizedTranscript,
    TranscriptSegment,
    VideoProcessingInput,
)
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m04_ingestion.config import IngestionConfig
from backend.app.modules.m04_ingestion.enums import (
    CandidateType,
    EvidenceModality,
    EvidenceQualityState,
    IngestionOutcomeStatus,
)
from backend.app.modules.m04_ingestion.evidence.evidence_aligner import (
    align_transcript_with_frames,
    associate_document_text_with_images,
)
from backend.app.modules.m04_ingestion.evidence.procedural_candidate_extractor import (
    extract_procedural_candidates,
)
from backend.app.modules.m04_ingestion.evidence.quality_analyzer import (
    build_source_artifact,
    evaluate_evidence_quality,
)
from backend.app.modules.m04_ingestion.extractors.text_extractor import (
    extract_markdown_structure,
    extract_plain_text,
)
from backend.app.modules.m04_ingestion.extractors.video_extractor import detect_duplicate_frames
from backend.app.modules.m04_ingestion.orchestration.extraction_planner import (
    generate_extraction_plan,
    validate_extraction_plan,
)
from backend.app.modules.m04_ingestion.orchestration.ingestion_pipeline import (
    execute_ingestion_pipeline,
)
from backend.app.modules.m04_ingestion.orchestration.modality_router import route_resource_modality
from backend.app.modules.m04_ingestion.perception.image_utils import (
    evaluate_image_quality,
    preprocess_image,
)
from backend.app.modules.m04_ingestion.perception.spatial_features import (
    extract_spatial_features,
    normalize_coordinates,
    transform_box_to_original,
)
from backend.app.modules.m04_ingestion.schemas import (
    DetectedObject,
    ExtractionPlan,
    ReferenceFrame,
)
from PIL import Image, ImageDraw


@pytest.fixture()
async def m04_client(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, Path]]:
    """
    Input:
        tmp_path (Path):
            Pytest temporary directory for isolated file storage.

    Processing:
        1. Configure AppSettings with in-memory async SQLite and temporary storage.
        2. Create all Module 1-4 tables from `Base.metadata`.
        3. Yield `(client, storage_root)`.

    Output:
        AsyncIterator[tuple[httpx.AsyncClient, Path]]:
            Isolated HTTP test client and temporary storage root.

    Edge Cases Considered:
        - Keeps all test artifacts inside `tmp_path`.
    """
    settings = AppSettings(
        _env_file=None,
        app_name="HunarVerse AI",
        environment="test",
        ai_provider="mock",
        mock_mode=True,
        database_url="sqlite+aiosqlite:///:memory:",
        storage_root_dir=str(tmp_path / "data"),
    )
    app = create_application(settings)
    transport = httpx.ASGITransport(app=app)
    async with (
        application_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        async with app.state.db_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield client, tmp_path / "data"


def test_normalize_coordinates_and_spatial_features() -> None:
    """
    Input:
        None.

    Processing:
        1. Normalize a valid pixel bounding box and transform a resized box back.
        2. Reject zero dimensions, inverted boxes, out-of-bounds boxes, and NaN values.
        3. Compute uncalibrated spatial features for two detections and zero detections.

    Output:
        None: Passes when geometry math and validation rules hold.

    Edge Cases Considered:
        - Tests NaN, out-of-bounds, degenerate box, and empty detection list.
    """
    assert normalize_coordinates((100.0, 50.0, 200.0, 150.0), 400, 200) == (
        0.25,
        0.25,
        0.5,
        0.75,
    )
    assert transform_box_to_original((50.0, 25.0, 100.0, 75.0), 0.5, 0.5) == (
        100.0,
        50.0,
        200.0,
        150.0,
    )

    for bad_box, w, h in (
        ((0.0, 0.0, 10.0, 10.0), 0, 100),
        ((20.0, 0.0, 10.0, 10.0), 100, 100),
        ((-1.0, 0.0, 10.0, 10.0), 100, 100),
        ((0.0, 0.0, 150.0, 10.0), 100, 100),
        ((float("nan"), 0.0, 10.0, 10.0), 100, 100),
    ):
        with pytest.raises(ValidationError):
            normalize_coordinates(bad_box, w, h)

    objs = [
        DetectedObject(
            object_id="o1",
            label="needle",
            bounding_box=(0.0, 0.0, 100.0, 100.0),
            provider="mock",
            model_version="v1",
        ),
        DetectedObject(
            object_id="o2",
            label="fabric",
            bounding_box=(100.0, 0.0, 200.0, 100.0),
            provider="mock",
            model_version="v1",
        ),
    ]
    feats = extract_spatial_features(objs, 400, 200)
    assert feats["object_count"] == 2.0
    assert feats["first_pair_center_distance_px"] == 100.0
    assert extract_spatial_features([], 400, 200) == {"object_count": 0.0}


def test_image_preprocessing_quality_and_corruption(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path):
            Temporary directory for synthetic PNG fixtures.

    Processing:
        1. Create a crisp 800x600 image with high-contrast shapes.
        2. Evaluate quality and preprocess with `max_dimension=400`.
        3. Verify proportional resize transformation ratios.
        4. Write corrupted bytes and verify `is_corrupted=True` and `FAILED` state.

    Output:
        None: Passes when image quality, resize transforms, and corruption checks hold.

    Edge Cases Considered:
        - Handles unreadable/corrupted image files without crashing.
    """
    src = tmp_path / "sample.png"
    img = Image.new("RGB", (800, 600), "#FFFFFF")
    draw = ImageDraw.Draw(img)
    draw.rectangle([100, 100, 700, 500], fill="#000000")
    img.save(src)

    quality = evaluate_image_quality(src)
    assert quality.is_corrupted is False
    assert quality.width == 800
    assert quality.height == 600
    assert quality.quality_state == EvidenceQualityState.AVAILABLE

    out = tmp_path / "processed.png"
    tx = preprocess_image(src, out, max_dimension=400)
    assert tx["processed_width"] == 400
    assert tx["scale_x"] == 0.5
    assert out.is_file()

    bad = tmp_path / "corrupt.png"
    bad.write_bytes(b"not-an-image")
    bad_q = evaluate_image_quality(bad)
    assert bad_q.is_corrupted is True
    assert bad_q.quality_state == EvidenceQualityState.FAILED


def test_routing_planner_and_validation() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify uploaded VIDEO and acquired YOUTUBE route to shared `'video'` pipeline.
        2. Verify transcript-only YouTube routes to `'transcript_only'`.
        3. Verify text/markdown plan disables YOLO and MediaPipe.
        4. Verify `validate_extraction_plan()` rejects unknown arbitrary tool names.

    Output:
        None: Passes when modality routing and capability allowlist checks hold.

    Edge Cases Considered:
        - Prevents arbitrary tool execution from future LLM-generated plans.
    """
    base = {
        "resource_id": uuid.uuid4(),
        "resource_version_id": uuid.uuid4(),
        "learner_id": uuid.uuid4(),
        "goal_id": uuid.uuid4(),
        "requires_speech_to_text": False,
        "processing_strategy": ProcessingStrategy.DENSE_ADAPTIVE_MULTIMODAL,
        "acquisition_status": AcquisitionStatus.COMPLETED,
        "ingestion_status": IngestionStatus.PENDING,
    }
    yt_vid = VideoProcessingInput(
        resource_type=ResourceType.YOUTUBE, media_available=True, transcript_available=True, **base
    )
    up_vid = VideoProcessingInput(
        resource_type=ResourceType.VIDEO, media_available=True, transcript_available=False, **base
    )
    yt_tr = VideoProcessingInput(
        resource_type=ResourceType.YOUTUBE, media_available=False, transcript_available=True, **base
    )
    md_doc = VideoProcessingInput(
        resource_type=ResourceType.MARKDOWN,
        media_available=True,
        transcript_available=False,
        **base,
    )

    assert route_resource_modality(yt_vid) == "video"
    assert route_resource_modality(up_vid) == "video"
    assert route_resource_modality(yt_tr) == "transcript_only"

    plan_md = generate_extraction_plan(md_doc, IngestionConfig())
    assert "object_detection" in plan_md.disabled_operations
    assert "hand_landmarks" in plan_md.disabled_operations
    validate_extraction_plan(plan_md)

    with pytest.raises(ValidationError):
        validate_extraction_plan(ExtractionPlan(required_operations=["arbitrary_shell_exec"]))


def test_text_extraction_alignment_candidates_and_dedup_frames() -> None:
    """
    Input:
        None.

    Processing:
        1. Extract Markdown headings, steps, code blocks, and plain text offsets.
        2. Align timestamped transcript artifacts with reference frames.
        3. Deduplicate frames sharing identical `frame_hash`.
        4. Extract procedural step and warning candidates marked `UNVALIDATED_CANDIDATE`.
        5. Verify evidence quality returns UNOBSERVABLE for empty text.

    Output:
        None: Passes when evidence extraction, alignment, and quality checks succeed.

    Edge Cases Considered:
        - Tests transcript-only alignment (no frames) and document page matching.
    """
    md = (
        "# PowerPoint\n1. Open the Animations tab.\n"
        "2. Avoid cluttering slides.\n```python\nprint(1)\n```"
    )
    parsed = extract_markdown_structure(md)
    assert parsed["headings"] == ["PowerPoint"]
    assert len(parsed["steps"]) == 2  # type: ignore[arg-type]
    assert parsed["code_blocks"] == ["print(1)"]

    blocks = extract_plain_text("First paragraph.\n\nSecond paragraph.")
    assert len(blocks) == 2

    rid, vid, lid, gid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    art = build_source_artifact(
        resource_id=rid,
        resource_version_id=vid,
        learner_id=lid,
        goal_id=gid,
        artifact_type="transcript_segment",
        modality=EvidenceModality.AUDIO_TRANSCRIPT,
        original_text="Click the Animations tab. Avoid extra transitions.",
        source_locator="ts:10000-14000",
        start_timestamp_ms=10000,
        end_timestamp_ms=14000,
        extraction_method="mock",
        provider_name="manual_caption",
    )
    frames = detect_duplicate_frames(
        [
            ReferenceFrame(
                frame_id="f1", resource_version_id=vid, timestamp_ms=11000, frame_hash="aaa"
            ),
            ReferenceFrame(
                frame_id="f2", resource_version_id=vid, timestamp_ms=12000, frame_hash="aaa"
            ),
            ReferenceFrame(
                frame_id="f3", resource_version_id=vid, timestamp_ms=50000, frame_hash="bbb"
            ),
        ]
    )
    assert [f.frame_id for f in frames] == ["f1", "f3"]

    groups = align_transcript_with_frames(vid, [art], frames)
    assert groups[0].frame_ids == ["f1"]
    assert groups[0].alignment_method == "timestamp_overlap"

    no_frame_groups = align_transcript_with_frames(vid, [art], [])
    assert no_frame_groups[0].alignment_method == "transcript_only"

    doc_groups = associate_document_text_with_images(vid, [art], [])
    assert doc_groups[0].alignment_method == "text_only"

    cands = extract_procedural_candidates(vid, [art])
    assert any(c.candidate_type == CandidateType.WARNING for c in cands)
    assert all(c.validation_status == "UNVALIDATED_CANDIDATE" for c in cands)
    assert evaluate_evidence_quality("   ") == EvidenceQualityState.UNOBSERVABLE


def test_transcript_only_youtube_pipeline(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path):
            Temporary storage directory.

    Processing:
        1. Store a normalized transcript JSON artifact in local storage.
        2. Run `execute_ingestion_pipeline()` on a transcript-only YouTube manifest.
        3. Verify transcript artifacts, candidate steps, and explicit visual-missing warning.

    Output:
        None: Passes when transcript-only ingestion works without fabricating visuals.

    Edge Cases Considered:
        - Preserves `reference_frame_count == 0` when video media is unavailable.
    """
    storage = LocalStorageProvider(tmp_path / "data")
    rid, vid, lid, gid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    t_doc = NormalizedTranscript(
        resource_id=rid,
        resource_version_id=vid,
        language="en-IN",
        source_type=CaptionSourceType.MANUAL_CAPTION,
        segments=[
            TranscriptSegment(
                segment_id="segment-001",
                start_seconds=5.0,
                end_seconds=10.0,
                text="Open the Excel workbook and select cell B2.",
                language="en-IN",
                source_type=CaptionSourceType.MANUAL_CAPTION,
            )
        ],
    )
    t_key = storage.build_artifact_key(lid, gid, rid, vid, "transcript.json")
    storage.save_bytes(t_key, json.dumps(t_doc.model_dump(mode="json")).encode())

    manifest = VideoProcessingInput(
        resource_id=rid,
        resource_version_id=vid,
        learner_id=lid,
        goal_id=gid,
        resource_type=ResourceType.YOUTUBE,
        media_available=False,
        transcript_available=True,
        transcript_storage_key=t_key,
        requires_speech_to_text=False,
        processing_strategy=ProcessingStrategy.TRANSCRIPT_ONLY,
        acquisition_status=AcquisitionStatus.PARTIAL,
        ingestion_status=IngestionStatus.PENDING,
    )
    out = execute_ingestion_pipeline(manifest, storage)
    assert out.result.processing_status == IngestionOutcomeStatus.COMPLETED
    assert out.result.artifact_count == 1
    assert out.result.reference_frame_count == 0
    assert out.result.procedural_candidate_count >= 1
    assert any("Visual evidence unavailable" in w for w in out.result.warnings)


async def test_api_ingest_markdown_and_cross_learner_isolation(
    m04_client: tuple[httpx.AsyncClient, Path],
) -> None:
    """
    Input:
        m04_client (tuple[httpx.AsyncClient, Path]):
            Isolated test client and temporary storage root fixture.

    Processing:
        1. Register Learner A and Learner B, upload a Markdown instruction guide for A.
        2. Call `POST /api/v1/resources/{id}/ingest` and verify persisted `SourceArtifact`s.
        3. Call `GET /api/v1/resources/{id}/artifacts` as A (200) and as B (403).

    Output:
        None: Passes when end-to-end API ingestion and authorization work properly.

    Edge Cases Considered:
        - Confirms Markdown instructions do not fabricate reference images or run YOLO.
    """
    client, _ = m04_client
    reg_a = await client.post(
        "/api/v1/learners",
        json={"email": "m4a@example.com", "password": "StrongPassword123!", "display_name": "A"},
    )
    reg_b = await client.post(
        "/api/v1/learners",
        json={"email": "m4b@example.com", "password": "StrongPassword123!", "display_name": "B"},
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    goal_a = await client.post(
        "/api/v1/learners/me/goals",
        headers=headers_a,
        json={"skill_name": "PowerPoint", "learning_objective": "Learn animations"},
    )
    gid = goal_a.json()["goal_id"]

    md_bytes = b"# Animations\n1. Open the Animations tab.\n2. Click Fade entrance effect.\n"
    up = await client.post(
        f"/api/v1/learners/me/goals/{gid}/resources/files",
        headers=headers_a,
        files={"file": ("ppt_guide.md", md_bytes, "text/markdown")},
    )
    assert up.status_code == 201
    rid = up.json()["resource_id"]

    ing = await client.post(f"/api/v1/resources/{rid}/ingest", headers=headers_a)
    assert ing.status_code == 200, ing.text
    res = ing.json()
    assert res["processing_status"] == "COMPLETED"
    assert res["artifact_count"] == 2
    assert res["reference_frame_count"] == 0
    assert res["procedural_candidate_count"] == 2

    arts = await client.get(f"/api/v1/resources/{rid}/artifacts", headers=headers_a)
    assert arts.status_code == 200
    assert len(arts.json()) == 2

    denied = await client.get(f"/api/v1/resources/{rid}/artifacts", headers=headers_b)
    assert denied.status_code == 403
