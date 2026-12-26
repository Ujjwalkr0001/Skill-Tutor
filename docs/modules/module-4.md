# Module 4 — Multimodal Ingestion and Reference Evidence Extraction

## 1. Module Objective

Module 4 converts registered learning resources (via Module 3's unified `VideoProcessingInput` manifest) into structured, provenance-tagged, reusable multimodal evidence (`SourceArtifact`, `ReferenceFrame`, `ReferenceFeatureState`, `AlignedEvidenceGroup`, `ProceduralCandidate`, and `IngestionResult`).

## 2. Components & Architecture

- `orchestration/` — `capability_registry.py` (lazy `find_spec()` probes), `modality_router.py` (shared `video` route for uploaded & YouTube videos), `extraction_planner.py` (deterministic planner + allowlist validator), `ingestion_pipeline.py` (end-to-end execution + timings).
- `perception/` — Shared offline/live interfaces (`ObjectDetectionProvider`, `LandmarkProvider`, `OCRBlockProvider`), `spatial_features.py` (`normalize_coordinates()`, `transform_box_to_original()`, `extract_spatial_features()`), `image_utils.py` (Pillow EXIF orientation, resize transforms, blur/resolution/corruption checks).
- `extractors/` — `text_extractor.py` (plain text offsets & Markdown structure), `video_extractor.py` (FFmpeg audio extraction, frame sampling, duplicate frame deduplication).
- `evidence/` — `evidence_aligner.py` (timestamp overlap & page matching), `procedural_candidate_extractor.py` (rule-based unvalidated steps/warnings), `quality_analyzer.py` (`evaluate_evidence_quality()`, `build_source_artifact()`).
- `repository.py` — PostgreSQL persistence for `source_artifacts` and `ingestion_runs` (`0003_m04_ingestion`), idempotent per version.
- `router.py` — `POST /api/v1/resources/{resource_id}/ingest` and `GET /api/v1/resources/{resource_id}/artifacts`.

## 3. Database Schema (Alembic `0003_m04_ingestion`)

- `source_artifacts` (FKs → `resources`, `resource_versions`, `learners`, `learning_goals` CASCADE)
- `ingestion_runs` (FKs → `resources`, `resource_versions` CASCADE)

## 4. Actual Verification Results (2026-12-26)

- `alembic upgrade head` (live Neon PostgreSQL `production` branch): **Succeeded** (`0003_m04_ingestion`)
- `pytest tests/unit/test_module_01.py tests/unit/test_module_02.py tests/unit/test_module_03.py tests/unit/test_module_04.py tests/contracts/test_docstrings.py -v` → **37 passed in 2.99s**
- `pytest tests/integration/test_module_04_ingestion.py -v` (live Neon PostgreSQL `test` branch) → **1 passed in 12.65s**
- Workflow diagram: [graph-4.png](../graphs/graph-4.png) ([graph-4.dot](../graphs/graph-4.dot))

## 5. Known Limitations & Honest Capability Reporting

- Optional heavy libraries (`pymupdf`, `ultralytics`/YOLO, `mediapipe`, `opencv`) are **not** installed or auto-downloaded at startup; they are reported explicitly in `unsupported_operations` rather than faking results.
- Live Sarvam Saaras/Vision API calls are not invoked in the default offline pipeline/tests.
- Procedural candidates are tagged `UNVALIDATED_CANDIDATE` and prepared for Module 6 graph construction.

## 6. Module 5 Integration Contract

Module 5 (**Multimodal Knowledge Processing and Indexing**) consumes persisted `SourceArtifact` records from `source_artifacts` (via `IngestionRepository.list_artifacts_for_resource()` or `GET /api/v1/resources/{resource_id}/artifacts`) to perform semantic chunking, embedding generation, and FAISS vector indexing.
