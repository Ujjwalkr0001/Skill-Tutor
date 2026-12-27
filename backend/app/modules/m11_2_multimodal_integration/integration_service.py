"""Unified adapter invoking actual Module 03 storage, Module 04 ingestion, and M05 processing."""

from __future__ import annotations

import hashlib
import io
import uuid
import wave
from pathlib import Path

from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    IngestionStatus,
    ProcessingStrategy,
    ResourceType,
)
from backend.app.modules.m03_resources.schemas import VideoProcessingInput
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m04_ingestion.orchestration.ingestion_pipeline import (
    execute_ingestion_pipeline,
)
from backend.app.modules.m05_knowledge.chunking import create_knowledge_chunks
from backend.app.modules.m05_knowledge.evidence import build_multimodal_knowledge_unit
from backend.app.modules.m11_2_multimodal_integration.config import (
    MultimodalIntegrationConfig,
    load_multimodal_integration_config,
)
from backend.app.modules.m11_2_multimodal_integration.schemas import (
    AcquisitionCapabilityContract,
    ArtifactValidationRecord,
    MultimodalIntegrationResult,
)
from backend.app.modules.m11_curriculum_planning.schemas import AcquisitionState


def detect_mime_from_bytes(raw: bytes, fallback_mime: str | None = None) -> str:
    """
    Input:
        raw (bytes): Leading or full file bytes.
        fallback_mime (str | None): Optional declared MIME hint.

    Processing:
        1. Inspect binary magic signatures (`%PDF-`, PNG, JPEG, RIFF/WAVE, MP4 `ftyp`).
        2. Fall back to UTF-8 text detection or `fallback_mime`.

    Output:
        str: Detected MIME type string.

    Edge Cases Considered:
        - Does NOT trust URL/file extensions alone.
    """
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        return "audio/wav"
    if len(raw) >= 12 and raw[4:8] == b"ftyp":
        return "video/mp4"
    try:
        raw[:512].decode("utf-8")
        return fallback_mime or "text/plain"
    except UnicodeDecodeError:
        return fallback_mime or "application/octet-stream"


def _mime_to_resource_type(mime: str) -> ResourceType:
    """
    Input:
        mime (str): Detected MIME type.

    Processing:
        1. Map MIME family onto existing Module 03 `ResourceType`.

    Output:
        ResourceType: Matching M03 resource type enum.

    Edge Cases Considered:
        - Maps unknown binary types cleanly to `DOCUMENT`.
    """
    if mime.startswith("image/"):
        return ResourceType.IMAGE
    if mime.startswith("audio/"):
        return ResourceType.AUDIO
    if mime.startswith("video/"):
        return ResourceType.VIDEO
    if mime.startswith("text/"):
        return ResourceType.TEXT
    if mime == "application/pdf":
        return ResourceType.PDF
    return ResourceType.TEXT


def _inspect_wav_metadata(raw: bytes) -> tuple[float | None, int | None, int | None]:
    """
    Input:
        raw (bytes): RIFF/WAVE audio file bytes.

    Processing:
        1. Parse WAV header via Python stdlib `wave` module.

    Output:
        tuple[float | None, int | None, int | None]:
            `(duration_seconds, sample_rate_hz, channels)`.

    Edge Cases Considered:
        - Returns `(None, None, None)` cleanly on corrupt WAV bytes.
    """
    try:
        with wave.open(io.BytesIO(raw), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.getnframes()
            ch = wf.getnchannels()
            dur = round(frames / float(rate), 3) if rate > 0 else None
            return dur, rate, ch
    except Exception:
        return None, None, None


class MultimodalResourceIntegrationService:
    """Integrates real Module 03 storage, Module 04 ingestion, and Module 05 knowledge units."""

    def __init__(
        self,
        config: MultimodalIntegrationConfig | None = None,
        storage: LocalStorageProvider | None = None,
    ) -> None:
        """
        Input:
            config (MultimodalIntegrationConfig | None): Optional config override.
            storage (LocalStorageProvider | None): Optional M03 local storage provider.

        Processing:
            1. Load config (flag defaults to `false`).
            2. Initialize M03 `LocalStorageProvider` and content-hash result cache.

        Output:
            None.

        Edge Cases Considered:
            - Zero cloud/Gemma calls made during ingestion.
        """
        self.config = config or load_multimodal_integration_config()
        root = Path(self.config.storage_root)
        root.mkdir(parents=True, exist_ok=True)
        self.storage = storage or LocalStorageProvider(root_dir=root)
        self._hash_cache: dict[str, MultimodalIntegrationResult] = {}

    def ingest_local_bytes(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        raw_bytes: bytes,
        filename: str,
        source_url: str | None = None,
        declared_mime: str | None = None,
        skill_name: str | None = None,
    ) -> MultimodalIntegrationResult:
        """
        Input:
            learner_id (uuid.UUID): Owning learner ID.
            goal_id (uuid.UUID): Associated goal ID.
            raw_bytes (bytes): Actual authorized resource bytes (never metadata-only).
            filename (str): Original filename hint.
            source_url (str | None): Optional provenance URL.
            declared_mime (str | None): Optional declared MIME header.
            skill_name (str | None): Optional skill context for M05 chunking.

        Processing:
            1. Compute SHA-256 content hash and reuse cached result if unchanged.
            2. Detect real MIME via magic bytes (never trust extension alone).
            3. Store original bytes in M03 `LocalStorageProvider`.
            4. Construct real M03 `VideoProcessingInput` manifest.
            5. Invoke real M04 `execute_ingestion_pipeline(manifest, storage)`.
            6. Validate WAV metadata (for audio) or flag missing `pypdf`/`fitz` honestly
               (for binary PDFs).
            7. Invoke real M05 `create_knowledge_chunks()` + `build_multimodal_knowledge_unit()`.

        Output:
            MultimodalIntegrationResult: Traceable real artifacts, frame count, and M05 KU IDs.

        Edge Cases Considered:
            - Refuses bytes exceeding `max_media_bytes`.
            - Never fabricates PDF text or video frames when extractors are absent.
            - Repeated identical bytes hit SHA-256 cache cleanly (`cached_reuse=True`).
        """
        res_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        if not raw_bytes:
            return MultimodalIntegrationResult(
                resource_id=str(res_id),
                resource_version_id=str(ver_id),
                acquisition_state=AcquisitionState.ACQUISITION_FAILED,
                capability=AcquisitionCapabilityContract(
                    resource_id=str(res_id),
                    limitations=["Empty file bytes."],
                ),
                limitations=["Cannot ingest empty resource bytes."],
            )
        if len(raw_bytes) > self.config.max_media_bytes:
            return MultimodalIntegrationResult(
                resource_id=str(res_id),
                resource_version_id=str(ver_id),
                acquisition_state=AcquisitionState.ACQUISITION_BLOCKED,
                capability=AcquisitionCapabilityContract(
                    resource_id=str(res_id),
                    limitations=["Resource exceeds configured max_media_bytes limit."],
                ),
                limitations=["Size limit exceeded."],
            )

        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        if content_hash in self._hash_cache:
            cached = self._hash_cache[content_hash].model_copy(deep=True)
            cached.cached_reuse = True
            return cached

        mime = detect_mime_from_bytes(raw_bytes, fallback_mime=declared_mime)
        rtype = _mime_to_resource_type(mime)
        ext = Path(filename).suffix.lower() or ".bin"
        storage_key = f"raw/{learner_id}/{res_id}/{ver_id}/original{ext}"
        stored_path = self.storage.root_dir / storage_key
        stored_path.parent.mkdir(parents=True, exist_ok=True)
        stored_path.write_bytes(raw_bytes)

        strategy = {
            ResourceType.VIDEO: ProcessingStrategy.DENSE_ADAPTIVE_MULTIMODAL,
            ResourceType.IMAGE: ProcessingStrategy.IMAGE_PROCESSING,
            ResourceType.AUDIO: ProcessingStrategy.AUDIO_TRANSCRIPTION,
            ResourceType.PDF: ProcessingStrategy.DOCUMENT_PROCESSING,
        }.get(rtype, ProcessingStrategy.TEXT_PROCESSING)
        manifest = VideoProcessingInput(
            resource_id=res_id,
            resource_version_id=ver_id,
            learner_id=learner_id,
            goal_id=goal_id,
            resource_type=rtype,
            source_url=source_url,
            media_available=True,
            transcript_available=False,
            video_storage_key=storage_key,
            has_audio=(rtype in {ResourceType.AUDIO, ResourceType.VIDEO}),
            requires_speech_to_text=(rtype == ResourceType.AUDIO),
            processing_strategy=strategy,
            acquisition_status=AcquisitionStatus.COMPLETED,
            ingestion_status=IngestionStatus.PENDING,
            provenance={"source_url": source_url, "content_hash": content_hash},
        )

        # Invoke ACTUAL Module 04 ingestion pipeline!
        m04_out = execute_ingestion_pipeline(manifest, self.storage)
        limitations = list(m04_out.result.warnings or [])

        validated: list[ArtifactValidationRecord] = []
        accessible_mods: list[str] = []

        if rtype == ResourceType.AUDIO and mime == "audio/wav":
            dur, rate, ch = _inspect_wav_metadata(raw_bytes)
            accessible_mods.append("audio")
            validated.append(
                ArtifactValidationRecord(
                    artifact_id=f"art_aud_{content_hash[:10]}",
                    resource_id=str(res_id),
                    modality="audio",
                    mime_type=mime,
                    storage_key=storage_key,
                    content_hash=content_hash,
                    is_readable=stored_path.exists() and dur is not None,
                    duration_seconds=dur,
                    source_provenance={
                        "source_url": source_url,
                        "sample_rate_hz": rate,
                        "channels": ch,
                    },
                    limitations=(
                        ["Phoneme-level pronunciation scoring requires a dedicated acoustic model."]
                    ),
                )
            )
            acq_state = (
                AcquisitionState.ACQUIRED
                if dur is not None
                else AcquisitionState.PARTIALLY_ACQUIRED
            )
        elif rtype == ResourceType.PDF:
            try:
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(raw_bytes))
                page_texts: list[str] = []
                for p_idx, page in enumerate(reader.pages, start=1):
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        page_texts.append(f"[Page {p_idx}] {txt}")
                combined_pdf_text = "\n".join(page_texts)
                accessible_mods.append("document")
                if combined_pdf_text:
                    # Feed real extracted PDF text into actual M05 chunking + KU builders!
                    from backend.app.modules.m04_ingestion.enums import (
                        ConfidenceType,
                        EvidenceModality,
                    )
                    from backend.app.modules.m04_ingestion.schemas import SourceArtifact

                    pdf_art = SourceArtifact(
                        artifact_id=f"art_pdf_{content_hash[:10]}",
                        resource_id=res_id,
                        resource_version_id=ver_id,
                        learner_id=learner_id,
                        goal_id=goal_id,
                        artifact_type="document_text",
                        modality=EvidenceModality.TEXT,
                        original_text=combined_pdf_text,
                        source_locator=storage_key,
                        page_number=1,
                        extraction_method="pypdf_native_text",
                        provider_name="pypdf",
                        confidence=1.0,
                        confidence_type=ConfidenceType.DETERMINISTIC,
                        evidence_quality="AVAILABLE",
                    )
                    m04_out.artifacts.append(pdf_art)
                    validated.append(
                        ArtifactValidationRecord(
                            artifact_id=pdf_art.artifact_id,
                            resource_id=str(res_id),
                            modality="document_pdf",
                            mime_type=mime,
                            storage_key=storage_key,
                            content_hash=content_hash,
                            is_readable=True,
                            source_provenance={
                                "source_url": source_url,
                                "page_count": len(reader.pages),
                                "extracted_chars": len(combined_pdf_text),
                                "extraction_method": "pypdf_native_text",
                            },
                        )
                    )
                    acq_state = AcquisitionState.ACQUIRED
                else:
                    limitations.append(
                        "PDF contained no selectable native text (may be scanned; OCR required)."
                    )
                    validated.append(
                        ArtifactValidationRecord(
                            artifact_id=f"art_pdf_{content_hash[:10]}",
                            resource_id=str(res_id),
                            modality="document_pdf_raw",
                            mime_type=mime,
                            storage_key=storage_key,
                            content_hash=content_hash,
                            is_readable=stored_path.exists(),
                            source_provenance={
                                "source_url": source_url,
                                "page_count": len(reader.pages),
                            },
                            limitations=["No native text layer; scanned PDF OCR pending."],
                        )
                    )
                    acq_state = AcquisitionState.PARTIALLY_ACQUIRED
            except Exception as exc:
                limitations.append(f"PDF extraction failed: {exc}")
                acq_state = AcquisitionState.ACQUISITION_FAILED
        else:
            for art in m04_out.artifacts:
                accessible_mods.append(art.modality.value)
                art_loc = art.source_locator or storage_key
                exists = (self.storage.root_dir / art_loc).exists() if art_loc else False
                validated.append(
                    ArtifactValidationRecord(
                        artifact_id=str(art.artifact_id),
                        resource_id=str(res_id),
                        modality=art.modality.value,
                        mime_type=mime,
                        storage_key=art_loc,
                        content_hash=content_hash,
                        is_readable=exists or bool(art.original_text),
                        source_provenance={
                            "source_url": source_url,
                            "extraction_method": art.extraction_method,
                        },
                        limitations=list(art.limitations or []),
                    )
                )
            acq_state = (
                AcquisitionState.ACQUIRED
                if validated
                else AcquisitionState.PARTIALLY_ACQUIRED
            )

        # Invoke ACTUAL Module 05 chunking and knowledge unit builders!
        chunks = create_knowledge_chunks(m04_out.artifacts, skill_name=skill_name)
        ku_ids: list[str] = []
        for ch in chunks:
            ku = build_multimodal_knowledge_unit(
                learner_id=learner_id,
                goal_id=goal_id,
                chunk=ch,
                source_artifacts=m04_out.artifacts,
            )
            ku_ids.append(str(ku.knowledge_unit_id))

        result = MultimodalIntegrationResult(
            resource_id=str(res_id),
            resource_version_id=str(ver_id),
            acquisition_state=acq_state,
            capability=AcquisitionCapabilityContract(
                resource_id=str(res_id),
                detected_mime_type=mime,
                available_modalities=[rtype.value],
                accessible_modalities=sorted(set(accessible_mods)),
                acquisition_method="local_bytes_m03_m04_m05",
                permission_status="authorized_local",
                limitations=limitations,
            ),
            validated_artifacts=validated,
            reference_frame_count=len(m04_out.reference_frames),
            knowledge_chunk_count=len(chunks),
            knowledge_unit_ids=ku_ids,
            cached_reuse=False,
            limitations=limitations,
        )
        self._hash_cache[content_hash] = result.model_copy(deep=True)
        return result

    def handle_metadata_only_url(self, resource_id: str, url: str) -> MultimodalIntegrationResult:
        """
        Input:
            resource_id (str): External discovery resource ID.
            url (str): Non-downloadable metadata-only URL (e.g., YouTube watch link).

        Processing:
            1. Preserve URL and explicitly flag `METADATA_ONLY` with `supplementary_triggered=True`.

        Output:
            MultimodalIntegrationResult: Honest metadata-only outcome (zero fabricated artifacts).

        Edge Cases Considered:
            - Never bypasses platform download restrictions or creates fake artifact paths.
        """
        return MultimodalIntegrationResult(
            resource_id=resource_id,
            resource_version_id=resource_id,
            acquisition_state=AcquisitionState.METADATA_ONLY,
            capability=AcquisitionCapabilityContract(
                resource_id=resource_id,
                detected_mime_type="text/html",
                available_modalities=["video_metadata"],
                accessible_modalities=[],
                acquisition_method="metadata_only",
                permission_status="download_not_authorized",
                limitations=[
                    f"URL '{url}' cannot provide authorized media bytes automatically."
                ],
            ),
            validated_artifacts=[],
            supplementary_triggered=True,
            limitations=[
                "Metadata-only URL cannot satisfy actual visual/audio reference requirements."
            ],
        )
