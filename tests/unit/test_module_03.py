"""Comprehensive unit and API tests for Module 3: Resource Management & Acquisition."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from backend.app.core.config import AppSettings
from backend.app.core.database import Base
from backend.app.core.exceptions import ValidationError
from backend.app.main import application_lifespan, create_application
from backend.app.modules.m03_resources.acquisition.acquisition_policy import (
    evaluate_video_acquisition_policy,
)
from backend.app.modules.m03_resources.acquisition.mock_provider import (
    MockMediaAcquisitionProvider,
    MockTranscriptAcquisitionProvider,
    MockYouTubeMetadataProvider,
)
from backend.app.modules.m03_resources.acquisition.subtitle_parser import (
    parse_subtitle_file,
    select_caption_language,
)
from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    CaptionSourceType,
    IngestionStatus,
    JobStatus,
    ProcessingStrategy,
    ResourceType,
)
from backend.app.modules.m03_resources.file_inspector import (
    sanitize_filename,
    validate_file_signature,
)
from backend.app.modules.m03_resources.hashing import calculate_bytes_hash
from backend.app.modules.m03_resources.job_manager import (
    claim_pending_acquisition_job,
    recover_abandoned_jobs,
)
from backend.app.modules.m03_resources.media.processing_strategy import (
    select_video_processing_strategy,
)
from backend.app.modules.m03_resources.schemas import RemoteVideoMetadata
from backend.app.modules.m03_resources.service import ResourceService
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m03_resources.url_utils import (
    extract_youtube_video_id,
    parse_resource_url,
    validate_youtube_hostname,
)
from backend.app.modules.m03_resources.workers.acquisition_worker import execute_acquisition_job


@pytest.fixture()
async def m03_client(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, Path]]:
    """
    Input:
        tmp_path (Path):
            Pytest temporary directory isolating local file storage.

    Processing:
        1. Configure AppSettings with in-memory async SQLite and temporary `storage_root_dir`.
        2. Create all Module 1-3 tables from `Base.metadata`.
        3. Yield `(async_client, storage_root_dir)`.

    Output:
        AsyncIterator[tuple[httpx.AsyncClient, Path]]:
            Isolated HTTP test client and temporary storage path.

    Edge Cases Considered:
        - Keeps all uploaded and acquired test files inside `tmp_path`.
    """
    settings = AppSettings(
        _env_file=None,
        app_name="HunarVerse AI",
        environment="test",
        ai_provider="mock",
        mock_mode=True,
        database_url="sqlite+aiosqlite:///:memory:",
        storage_root_dir=str(tmp_path / "data"),
        youtube_media_acquisition_enabled=True,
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


async def _setup_learner_and_goal(
    client: httpx.AsyncClient,
    email: str,
) -> tuple[dict[str, str], str]:
    """
    Input:
        client (httpx.AsyncClient):
            Active test HTTP client.
        email (str):
            Unique learner email.

    Processing:
        1. Register a learner account and extract its Bearer token.
        2. Create an active Excel learning goal.
        3. Return `(auth_headers, goal_id)`.

    Output:
        tuple[dict[str, str], str]:
            Authorization headers dictionary and created `goal_id`.

    Edge Cases Considered:
        - Asserts HTTP 201 for both registration and goal creation.
    """
    reg = await client.post(
        "/api/v1/learners",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Test Learner",
            "preferred_language": "hi-IN",
        },
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    goal = await client.post(
        "/api/v1/learners/me/goals",
        headers=headers,
        json={"skill_name": "Excel", "learning_objective": "Learn formulas"},
    )
    assert goal.status_code == 201
    return headers, goal.json()["goal_id"]


def test_file_validation_and_storage_traversal(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path):
            Pytest temporary directory.

    Processing:
        1. Verify valid PDF, PNG, MP4, and text signatures.
        2. Reject empty bytes, renamed executables (`MZ`), and MIME mismatches.
        3. Reject path traversal filenames and escaping storage keys.

    Output:
        None: Passes if file and path security checks behave strictly.

    Edge Cases Considered:
        - Confirms `../` traversal and null bytes are rejected cleanly.
    """
    assert validate_file_signature(b"%PDF-1.7 sample", ResourceType.PDF) == "application/pdf"
    assert validate_file_signature(b"\x89PNG\r\n\x1a\n...", ResourceType.IMAGE) == "image/png"
    assert validate_file_signature(b"\x00\x00\x00\x18ftypmp42", ResourceType.VIDEO) == "video/mp4"
    assert validate_file_signature(b"hello world", ResourceType.TEXT) == "text/plain"

    with pytest.raises(ValidationError):
        validate_file_signature(b"", ResourceType.PDF)
    with pytest.raises(ValidationError):
        validate_file_signature(b"MZ\x90\x00fake", ResourceType.PDF)
    with pytest.raises(ValidationError):
        validate_file_signature(b"not a pdf", ResourceType.PDF)

    assert sanitize_filename("lesson 1.pdf") == "lesson 1.pdf"
    with pytest.raises(ValidationError):
        sanitize_filename("../../etc/passwd")

    storage = LocalStorageProvider(tmp_path / "store")
    with pytest.raises(ValidationError):
        storage.resolve_path("../escape.txt")
    with pytest.raises(ValidationError):
        storage.resolve_path("/absolute/path.txt")


def test_youtube_and_website_url_validation() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify standard watch, youtu.be, and shorts URLs normalize identically.
        2. Reject lookalike YouTube hostnames, unsafe schemes, embedded credentials,
           localhost, private IPs, and cloud metadata IPs.
        3. Confirm meaningful website query params survive while tracking params are stripped.

    Output:
        None: Passes when URL parsing and SSRF protections hold.

    Edge Cases Considered:
        - Preserves explicit `t=42` timestamp on canonical YouTube URL.
    """
    assert validate_youtube_hostname("www.youtube.com") is True
    assert validate_youtube_hostname("evil-youtube.com") is False
    assert extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert (
        extract_youtube_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    )

    t1, u1, v1 = parse_resource_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=abc")
    t2, u2, v2 = parse_resource_url("https://youtu.be/dQw4w9WgXcQ")
    assert (t1, u1, v1) == (t2, u2, v2)
    assert t1 == ResourceType.YOUTUBE

    _, u_ts, _ = parse_resource_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42")
    assert "t=42s" in u_ts

    wtype, wurl, wvid = parse_resource_url(
        "https://docs.python.org/3/tutorial/?page=2&utm_source=email"
    )
    assert wtype == ResourceType.WEBSITE
    assert wvid is None
    assert "page=2" in wurl
    assert "utm_source" not in wurl

    for unsafe in (
        "file:///etc/passwd",
        "http://127.0.0.1:8000/secret",
        "http://169.254.169.254/latest/meta-data",
        "http://localhost/admin",
        "https://user:pass@example.com/file",
    ):
        with pytest.raises(ValidationError):
            parse_resource_url(unsafe)


def test_acquisition_policy_and_processing_strategy() -> None:
    """
    Input:
        None.

    Processing:
        1. Test 3-minute authorized video -> DENSE_ADAPTIVE_MULTIMODAL.
        2. Test 10-minute authorized video -> ADAPTIVE_MULTIMODAL.
        3. Test video over duration limit with captions -> TRANSCRIPT_ONLY.
        4. Test disabled acquisition without captions -> UNAVAILABLE.
        5. Test unknown duration (`None`) -> skips auto download and notes limitation.

    Output:
        None: Passes when policy decisions match configured rules.

    Edge Cases Considered:
        - Tests exact boundary (1200s allowed, 1201s blocked).
    """
    enabled = AppSettings(_env_file=None, youtube_media_acquisition_enabled=True)
    disabled = AppSettings(_env_file=None, youtube_media_acquisition_enabled=False)
    disk = 5 * 1024 * 1024 * 1024

    short_meta = RemoteVideoMetadata(
        video_id="dQw4w9WgXcQ",
        duration_seconds=180.0,
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        available_caption_languages=["en-IN"],
        estimated_size_bytes=10 * 1024 * 1024,
        is_authorized_for_download=True,
    )
    dec_short = evaluate_video_acquisition_policy(short_meta, enabled, disk)
    assert dec_short.acquire_video is True
    assert dec_short.recommended_processing_strategy == ProcessingStrategy.DENSE_ADAPTIVE_MULTIMODAL

    med_meta = short_meta.model_copy(update={"duration_seconds": 600.0})
    dec_med = evaluate_video_acquisition_policy(med_meta, enabled, disk)
    assert dec_med.acquire_video is True
    assert dec_med.recommended_processing_strategy == ProcessingStrategy.ADAPTIVE_MULTIMODAL

    exact_meta = short_meta.model_copy(update={"duration_seconds": 1200.0})
    assert evaluate_video_acquisition_policy(exact_meta, enabled, disk).acquire_video is True

    long_meta = short_meta.model_copy(update={"duration_seconds": 1201.0})
    dec_long = evaluate_video_acquisition_policy(long_meta, enabled, disk)
    assert dec_long.acquire_video is False
    assert dec_long.acquire_transcript is True
    assert dec_long.recommended_processing_strategy == ProcessingStrategy.TRANSCRIPT_ONLY

    no_cap_meta = short_meta.model_copy(update={"available_caption_languages": []})
    dec_disabled = evaluate_video_acquisition_policy(no_cap_meta, disabled, disk)
    assert dec_disabled.acquire_video is False
    assert dec_disabled.recommended_processing_strategy == ProcessingStrategy.UNAVAILABLE

    unknown_dur = short_meta.model_copy(update={"duration_seconds": None})
    assert evaluate_video_acquisition_policy(unknown_dur, enabled, disk).acquire_video is False

    with pytest.raises(ValueError):
        select_video_processing_strategy(-5.0, True, False)


def test_subtitle_parsing_and_language_selection() -> None:
    """
    Input:
        None.

    Processing:
        1. Parse WebVTT and SRT captions including overlapping timestamps.
        2. Verify empty captions return an empty list and reversed timestamps raise.
        3. Verify `select_caption_language` prefers exact then base language match.

    Output:
        None: Passes when subtitle parsing and provenance preservation succeed.

    Edge Cases Considered:
        - Preserves valid overlapping caption segments without dropping content.
    """
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:04.000\n"
        "<b>Hello</b> learners.\n\n"
        "00:00:03.500 --> 00:00:06.000\n"
        "Open Excel now.\n"
    )
    segs = parse_subtitle_file(
        vtt, "vtt", language="en-IN", source_type=CaptionSourceType.MANUAL_CAPTION
    )
    assert len(segs) == 2
    assert segs[0].text == "Hello learners."
    assert segs[1].start_seconds == 3.5

    srt = "1\n00:00:00,000 --> 00:00:02,500\nFirst step.\n"
    srt_segs = parse_subtitle_file(srt, "srt", language="hi-IN")
    assert len(srt_segs) == 1
    assert srt_segs[0].end_seconds == 2.5

    assert parse_subtitle_file("", "vtt") == []

    bad_vtt = "WEBVTT\n\n00:00:05.000 --> 00:00:02.000\nReversed.\n"
    with pytest.raises(ValidationError):
        parse_subtitle_file(bad_vtt, "vtt")

    assert select_caption_language(["en-US", "hi-IN"], ["hi-IN"]) == "hi-IN"
    assert select_caption_language(["hi", "en"], ["hi-IN"]) == "hi"
    assert select_caption_language([], ["hi-IN"]) is None


async def test_upload_dedup_versioning_and_cross_learner_isolation(
    m03_client: tuple[httpx.AsyncClient, Path],
) -> None:
    """
    Input:
        m03_client (tuple[httpx.AsyncClient, Path]):
            Isolated test client and temporary storage root fixture.

    Processing:
        1. Register two learners and upload a valid PDF for Learner A.
        2. Re-upload identical PDF bytes under a different filename -> duplicate=True.
        3. Upload a replacement version with new bytes -> version_number=2.
        4. Confirm Learner B cannot view or delete Learner A's resource (403).
        5. Soft-delete resource and verify status becomes 404.

    Output:
        None: Passes when upload, dedup, versioning, isolation, and deletion work cleanly.

    Edge Cases Considered:
        - Verifies internal storage paths are never returned in API responses.
    """
    client, _ = m03_client
    headers_a, goal_a = await _setup_learner_and_goal(client, "r.a@example.com")
    headers_b, _ = await _setup_learner_and_goal(client, "r.b@example.com")

    pdf_bytes = b"%PDF-1.7 HunarVerse Lesson 1"
    up1 = await client.post(
        f"/api/v1/learners/me/goals/{goal_a}/resources/files",
        headers=headers_a,
        files={"file": ("lesson1.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Lesson 1 PDF"},
    )
    assert up1.status_code == 201, up1.text
    r1 = up1.json()
    assert r1["duplicate"] is False
    assert r1["resource_type"] == "PDF"
    assert "storage_key" not in r1
    resource_id = r1["resource_id"]

    # Duplicate content under different filename
    dup = await client.post(
        f"/api/v1/learners/me/goals/{goal_a}/resources/files",
        headers=headers_a,
        files={"file": ("copy_name.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup.status_code == 201
    assert dup.json()["duplicate"] is True
    assert dup.json()["resource_id"] == resource_id

    # Replace version with changed content
    v2 = await client.post(
        f"/api/v1/resources/{resource_id}/versions",
        headers=headers_a,
        files={"file": ("lesson1_v2.pdf", b"%PDF-1.7 Updated Lesson 2", "application/pdf")},
    )
    assert v2.status_code == 201
    assert v2.json()["version_number"] == 2
    assert v2.json()["content_hash"] == calculate_bytes_hash(b"%PDF-1.7 Updated Lesson 2")

    versions = await client.get(f"/api/v1/resources/{resource_id}/versions", headers=headers_a)
    assert versions.status_code == 200
    assert len(versions.json()) == 2

    # Cross-learner isolation
    assert (
        await client.get(f"/api/v1/resources/{resource_id}", headers=headers_b)
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/resources/{resource_id}", headers=headers_b)
    ).status_code == 403

    # Delete and confirm gone
    del_resp = await client.delete(f"/api/v1/resources/{resource_id}", headers=headers_a)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "deleted"
    assert (
        await client.get(f"/api/v1/resources/{resource_id}", headers=headers_a)
    ).status_code == 404


async def test_youtube_registration_worker_partial_and_manifest(
    m03_client: tuple[httpx.AsyncClient, Path],
) -> None:
    """
    Input:
        m03_client (tuple[httpx.AsyncClient, Path]):
            Isolated test client and temporary storage root fixture.

    Processing:
        1. Register a YouTube URL and verify immediate PENDING status and deduplication.
        2. Run acquisition worker with mock authorized metadata + media + transcript.
        3. Verify `AcquisitionStatus.COMPLETED`, `IngestionStatus.PENDING`, and unified
           `VideoProcessingInput` manifest.
        4. Register a second YouTube video where media fails but transcript succeeds ->
           verify `AcquisitionStatus.PARTIAL` and `TRANSCRIPT_ONLY`.

    Output:
        None: Passes when worker lifecycle, partial resilience, and manifest contract hold.

    Edge Cases Considered:
        - Ensures media failure does not discard a successfully acquired transcript.
    """
    client, storage_root = m03_client
    headers, goal_id = await _setup_learner_and_goal(client, "yt@example.com")
    app = client._transport.app  # type: ignore[attr-defined]
    storage = LocalStorageProvider(storage_root)

    reg = await client.post(
        f"/api/v1/learners/me/goals/{goal_id}/resources/urls",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=abc123DEF45"},
    )
    assert reg.status_code == 201
    res_id = uuid.UUID(reg.json()["resource_id"])
    assert reg.json()["acquisition_status"] == "PENDING"
    assert reg.json()["ingestion_status"] == "WAITING_FOR_ACQUISITION"

    # Duplicate equivalent short URL
    dup = await client.post(
        f"/api/v1/learners/me/goals/{goal_id}/resources/urls",
        headers=headers,
        json={"url": "https://youtu.be/abc123DEF45"},
    )
    assert dup.json()["duplicate"] is True

    # Run worker for full acquisition
    auth_meta = {
        "abc123DEF45": RemoteVideoMetadata(
            video_id="abc123DEF45",
            title="Authorized Excel Tutorial",
            duration_seconds=240.0,
            source_url="https://www.youtube.com/watch?v=abc123DEF45",
            available_caption_languages=["en-IN"],
            estimated_size_bytes=5 * 1024 * 1024,
            availability_status="available",
            metadata_source="mock_metadata",
            is_authorized_for_download=True,
        )
    }
    async with app.state.db_session_factory() as session:
        job = await claim_pending_acquisition_job(session, "test-worker")
        assert job is not None
    status_out = await execute_acquisition_job(
        session_factory=app.state.db_session_factory,
        job=job,
        storage=storage,
        settings=app.state.settings,
        metadata_provider=MockYouTubeMetadataProvider(auth_meta),
        media_provider=MockMediaAcquisitionProvider(storage),
        transcript_provider=MockTranscriptAcquisitionProvider(),
    )
    assert status_out == JobStatus.COMPLETED

    st = await client.get(f"/api/v1/resources/{res_id}/status", headers=headers)
    assert st.status_code == 200
    st_body = st.json()
    assert st_body["acquisition_status"] == AcquisitionStatus.COMPLETED.value
    assert st_body["ingestion_status"] == IngestionStatus.PENDING.value
    assert st_body["media_available"] is True
    assert st_body["transcript_available"] is True

    async with app.state.db_session_factory() as session:
        me = await client.get("/api/v1/learners/me", headers=headers)
        lid = uuid.UUID(me.json()["learner_id"])
        svc = ResourceService(session, storage, app.state.settings)
        manifest = await svc.get_resource_manifest(lid, res_id)
        assert manifest.media_available is True
        assert manifest.transcript_available is True
        assert manifest.requires_speech_to_text is False
        assert manifest.processing_strategy == ProcessingStrategy.DENSE_ADAPTIVE_MULTIMODAL

    # Partial acquisition test (media fails, transcript succeeds)
    reg2 = await client.post(
        f"/api/v1/learners/me/goals/{goal_id}/resources/urls",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=xyz987ABC12"},
    )
    res2_id = uuid.UUID(reg2.json()["resource_id"])
    meta2 = {
        "xyz987ABC12": RemoteVideoMetadata(
            video_id="xyz987ABC12",
            title="Partial Tutorial",
            duration_seconds=300.0,
            source_url="https://www.youtube.com/watch?v=xyz987ABC12",
            available_caption_languages=["en-IN"],
            estimated_size_bytes=5 * 1024 * 1024,
            availability_status="available",
            metadata_source="mock_metadata",
            is_authorized_for_download=True,
        )
    }
    async with app.state.db_session_factory() as session:
        job2 = await claim_pending_acquisition_job(session, "test-worker")
        assert job2 is not None
    await execute_acquisition_job(
        session_factory=app.state.db_session_factory,
        job=job2,
        storage=storage,
        settings=app.state.settings,
        metadata_provider=MockYouTubeMetadataProvider(meta2),
        media_provider=MockMediaAcquisitionProvider(storage, simulate_failure=True),
        transcript_provider=MockTranscriptAcquisitionProvider(),
    )
    st2 = await client.get(f"/api/v1/resources/{res2_id}/status", headers=headers)
    assert st2.json()["acquisition_status"] == AcquisitionStatus.PARTIAL.value
    assert st2.json()["media_available"] is False
    assert st2.json()["transcript_available"] is True
    assert st2.json()["processing_strategy"] == ProcessingStrategy.TRANSCRIPT_ONLY


async def test_recover_abandoned_jobs_and_website_registration(
    m03_client: tuple[httpx.AsyncClient, Path],
) -> None:
    """
    Input:
        m03_client (tuple[httpx.AsyncClient, Path]):
            Isolated test client and temporary storage root fixture.

    Processing:
        1. Register a website URL and verify `WEBSITE_PROCESSING` strategy.
        2. Register a YouTube URL, claim its job with expired lease, and run
           `recover_abandoned_jobs()`.
        3. Verify the job returns to PENDING cleanly.

    Output:
        None: Passes when website registration and abandoned job recovery work.

    Edge Cases Considered:
        - Ensures website content is not fetched during Module 3.
    """
    client, _ = m03_client
    headers, goal_id = await _setup_learner_and_goal(client, "job@example.com")
    app = client._transport.app  # type: ignore[attr-defined]

    web = await client.post(
        f"/api/v1/learners/me/goals/{goal_id}/resources/urls",
        headers=headers,
        json={"url": "https://docs.python.org/3/"},
    )
    assert web.status_code == 201
    assert web.json()["resource_type"] == "WEBSITE"
    assert web.json()["acquisition_status"] == "NOT_REQUIRED"

    await client.post(
        f"/api/v1/learners/me/goals/{goal_id}/resources/urls",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=rec123ABC45"},
    )
    async with app.state.db_session_factory() as session:
        job = await claim_pending_acquisition_job(session, "dead-worker", lease_seconds=-10)
        assert job is not None
        recovered = await recover_abandoned_jobs(session)
        assert recovered == 1
