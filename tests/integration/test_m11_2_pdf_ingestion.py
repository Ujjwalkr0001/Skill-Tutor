"""Real PDF ingestion test verifying pypdf native text extraction + M05 knowledge units."""

from __future__ import annotations

import uuid
from pathlib import Path

from backend.app.modules.m11_2_multimodal_integration.config import MultimodalIntegrationConfig
from backend.app.modules.m11_2_multimodal_integration.integration_service import (
    MultimodalResourceIntegrationService,
)
from backend.app.modules.m11_curriculum_planning.schemas import AcquisitionState


def _build_minimal_text_pdf(text: str) -> bytes:
    """
    Input:
        text (str): ASCII educational sentence to embed in a valid PDF text stream.

    Processing:
        1. Assemble a valid PDF 1.4 document containing Helvetica font + single page stream.

    Output:
        bytes: Genuine selectable-text PDF file bytes readable by `pypdf`.

    Edge Cases Considered:
        - Escapes parentheses inside PDF literal string.
    """
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


def test_real_native_pdf_extraction_produces_m05_knowledge_units(tmp_path: Path) -> None:
    """
    Input:
        Pytest temporary directory.

    Processing:
        1. Build real selectable-text PDF bytes (`pypdf` decodable).
        2. Run `MultimodalResourceIntegrationService.ingest_local_bytes()`.
        3. Assert `ACQUIRED`, readable `document_pdf` artifact, and real M05 KU IDs.

    Output:
        None (asserts end-to-end real PDF ingestion).

    Edge Cases Considered:
        - Replaces the previous `PARTIALLY_ACQUIRED` blocker for native-text PDFs.
    """
    pdf_bytes = _build_minimal_text_pdf(
        "Step 1: Thread the needle carefully and make even running stitches."
    )
    svc = MultimodalResourceIntegrationService(
        config=MultimodalIntegrationConfig(
            multimodal_resource_integration_enabled=True,
            storage_root=str(tmp_path / "m112_pdf"),
        )
    )
    res = svc.ingest_local_bytes(
        uuid.uuid4(), uuid.uuid4(), pdf_bytes, "embroidery_guide.pdf", skill_name="embroidery"
    )
    assert res.acquisition_state == AcquisitionState.ACQUIRED
    assert res.validated_artifacts[0].modality == "document_pdf"
    assert res.validated_artifacts[0].source_provenance["page_count"] == 1
    assert res.knowledge_chunk_count >= 1
    assert len(res.knowledge_unit_ids) >= 1
