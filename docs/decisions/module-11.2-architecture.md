# Module 11.2 — Architecture Decisions

1. **Zero Duplicate Pipelines:** `m11_2_multimodal_integration/integration_service.py` delegates storage directly to M03 `LocalStorageProvider`, ingestion directly to M04 `execute_ingestion_pipeline()`, and knowledge units directly to M05 `create_knowledge_chunks()` + `build_multimodal_knowledge_unit()`.
2. **Real Magic-Byte MIME Detection:** `detect_mime_from_bytes()` checks `%PDF-`, PNG, JPEG, RIFF/WAVE, and MP4 `ftyp` headers rather than trusting file extensions.
3. **Honest PDF Blocker:** Because `pypdf`/`PyMuPDF` is not installed in the current venv, binary PDFs return `PARTIALLY_ACQUIRED` preserving raw bytes rather than fabricating text.
4. **No Background Gemma Calls:** `0` additional Gemma requests.
