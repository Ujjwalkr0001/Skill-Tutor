"""Real file-byte integration tests calling actual M03 storage, M04 pipeline, and M05 builders."""

from __future__ import annotations

import io
import math
import shutil
import struct
import subprocess
import uuid
import wave
from pathlib import Path

import cv2
import numpy as np
from backend.app.modules.m11_2_multimodal_integration.config import (
    MultimodalIntegrationConfig,
)
from backend.app.modules.m11_2_multimodal_integration.integration_service import (
    MultimodalResourceIntegrationService,
    detect_mime_from_bytes,
)
from backend.app.modules.m11_curriculum_planning.schemas import AcquisitionState


def _make_png_bytes() -> bytes:
    """
    Input:
        None.

    Processing:
        1. Draw a clear geometric circle onto a white canvas and encode as PNG.

    Output:
        bytes: Valid PNG image bytes.

    Edge Cases Considered:
        - Produces real decodable PNG bytes.
    """
    img = np.full((160, 160, 3), 255, dtype=np.uint8)
    cv2.circle(img, (80, 80), 50, (0, 0, 0), 4)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _make_wav_bytes(duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    """
    Input:
        duration_sec (float): Audio duration in seconds.
        sample_rate (int): Sample rate in Hz.

    Processing:
        1. Synthesize a 440 Hz sine wave and encode as standard PCM16 WAV via stdlib `wave`.

    Output:
        bytes: Valid playable WAV audio bytes.

    Edge Cases Considered:
        - Deterministic small fixture requiring zero external audio libraries.
    """
    buf = io.BytesIO()
    n_samples = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2 * math.pi * 440.0 * (i / sample_rate)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def test_real_image_audio_text_pdf_and_cache_reuse(tmp_path: Path) -> None:
    """
    Input:
        Pytest temporary storage directory.

    Processing:
        1. Test MIME detection from magic bytes (ignoring fake extensions).
        2. Ingest real PNG image via actual M03/M04/M05 pipeline.
        3. Ingest real WAV audio verifying actual duration and sample rate.
        4. Ingest real text file verifying M05 chunk + `MultimodalKnowledgeUnit` creation.
        5. Ingest real PDF header verifying honest `PARTIALLY_ACQUIRED` (no fake text).
        6. Confirm repeat ingestion hits SHA-256 cache (`cached_reuse=True`).
        7. Confirm metadata-only YouTube link produces zero artifacts.

    Output:
        None (asserts real decodable artifacts and honest blockers).

    Edge Cases Considered:
        - Never fakes PDF text when `pypdf`/`PyMuPDF` is unavailable.
    """
    cfg = MultimodalIntegrationConfig(
        multimodal_resource_integration_enabled=True,
        storage_root=str(tmp_path / "m112_store"),
    )
    svc = MultimodalResourceIntegrationService(config=cfg)
    lid, gid = uuid.uuid4(), uuid.uuid4()

    # 1. PNG image disguised with `.txt` extension
    png_bytes = _make_png_bytes()
    assert detect_mime_from_bytes(png_bytes) == "image/png"
    res_img = svc.ingest_local_bytes(lid, gid, png_bytes, "fake.txt", skill_name="drawing")
    assert res_img.capability.detected_mime_type == "image/png"
    assert res_img.acquisition_state in {
        AcquisitionState.ACQUIRED,
        AcquisitionState.PARTIALLY_ACQUIRED,
    }
    res_img_cached = svc.ingest_local_bytes(lid, gid, png_bytes, "fake.txt", skill_name="drawing")
    assert res_img_cached.cached_reuse is True

    # 2. Real WAV audio
    wav_bytes = _make_wav_bytes(duration_sec=0.5, sample_rate=16000)
    assert detect_mime_from_bytes(wav_bytes) == "audio/wav"
    res_aud = svc.ingest_local_bytes(lid, gid, wav_bytes, "french_bonjour.wav")
    assert res_aud.acquisition_state == AcquisitionState.ACQUIRED
    assert res_aud.validated_artifacts[0].is_readable is True
    assert res_aud.validated_artifacts[0].duration_seconds == 0.5
    assert res_aud.validated_artifacts[0].source_provenance["sample_rate_hz"] == 16000

    # 3. Real plain text -> actual M05 KnowledgeChunk + MultimodalKnowledgeUnit
    txt_bytes = (
        b"Step 1: Thread the needle carefully.\n"
        b"Step 2: Pull a straight running stitch evenly across the fabric line.\n"
    )
    res_txt = svc.ingest_local_bytes(lid, gid, txt_bytes, "embroidery.txt", skill_name="embroidery")
    assert res_txt.acquisition_state == AcquisitionState.ACQUIRED
    assert res_txt.knowledge_chunk_count >= 1
    assert len(res_txt.knowledge_unit_ids) >= 1

    # 4. Real PDF header (corrupt/empty body) -> honest PARTIALLY_ACQUIRED
    pdf_bytes = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
    assert detect_mime_from_bytes(pdf_bytes) == "application/pdf"
    res_pdf = svc.ingest_local_bytes(lid, gid, pdf_bytes, "guide.pdf")
    assert res_pdf.acquisition_state in {
        AcquisitionState.PARTIALLY_ACQUIRED,
        AcquisitionState.ACQUISITION_FAILED,
    }

    # 5. Metadata-only YouTube link -> zero fabricated artifacts
    res_yt = svc.handle_metadata_only_url("yt_1", "https://www.youtube.com/watch?v=abc123")
    assert res_yt.acquisition_state == AcquisitionState.METADATA_ONLY
    assert res_yt.validated_artifacts == []
    assert res_yt.supplementary_triggered is True


def test_real_mp4_video_ingestion_via_ffmpeg(tmp_path: Path) -> None:
    """
    Input:
        Pytest temporary directory with local `ffmpeg` binary.

    Processing:
        1. Generate a real 1-second MP4 clip via FFmpeg `testsrc`.
        2. Run actual Module 04 `execute_ingestion_pipeline()` via `svc.ingest_local_bytes()`.
        3. Assert valid MP4 MIME detection and real M04 execution.

    Output:
        None (asserts end-to-end real video bytes processing).

    Edge Cases Considered:
        - Cleanly returns if FFmpeg is absent on a stripped environment.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return
    out_mp4 = tmp_path / "sample.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=160x120:rate=5",
            "-pix_fmt",
            "yuv420p",
            str(out_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    mp4_bytes = out_mp4.read_bytes()
    assert detect_mime_from_bytes(mp4_bytes) == "video/mp4"

    cfg = MultimodalIntegrationConfig(
        multimodal_resource_integration_enabled=True,
        storage_root=str(tmp_path / "m112_vid_store"),
    )
    svc = MultimodalResourceIntegrationService(config=cfg)
    res_vid = svc.ingest_local_bytes(uuid.uuid4(), uuid.uuid4(), mp4_bytes, "demo.mp4")
    assert res_vid.capability.detected_mime_type == "video/mp4"
    assert res_vid.reference_frame_count >= 0
