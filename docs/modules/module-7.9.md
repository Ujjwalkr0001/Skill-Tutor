# Module 7.9 — Adaptive Multimodal Perception and Incremental OCR Optimization

## Overview

Module 7.9 replaces mandatory per-frame full-screen OCR with a **universal, cross-platform, freshness-aware adaptive perception pipeline** (`backend/app/modules/m07_9_perception/`) supporting desktop screens, mobile screens, and live cameras for digital, technical, and vocational skills.

## Implemented Components

- `enums.py` — `SourceType`, `PerceptionCapability`, `FreshnessStatus`, `QuestionDependency`, `ExecutionPriority`, `ObservationType`.
- `config.py` — `PerceptionConfig` with tunable diff, cache, refresh, camera quality, and backpressure thresholds.
- `schemas.py` — `BoundingBox`, `VisualFrame`, `FrameQualityMetadata`, `OCRRegionResult`, `OCRRegionState`, `ChangeAnalysisResult`, `PerceptionPlan`, `QuestionRoutingDecision`, `FreshObservation`, `AggregatedObservedState`.
- `frames.py` — `decode_image_bytes`, `normalize_frame`, `assess_frame_quality`, `has_camera_text_signal`, `AdaptiveFrameSampler`, `LatestFrameBuffer`.
- `change_detection.py` — `compute_region_hash`, `merge_nearby_regions`, `detect_scroll_shift` (`cv2.phaseCorrelate`), `detect_changed_regions` (with cursor-only filtering).
- `ocr_providers.py` — `OCRProvider` protocol, `RapidOCRProvider` (session reuse, warm-up, separate `det`/`rec`, `use_cls=False`), and explicit `MockOCRProvider` (test-only).
- `region_cache.py` — `SessionOCRCache` (isolated per session, region-hash lookup, partial invalidation, source-generation wipe, bounded memory).
- `incremental_ocr.py` — `IncrementalOCREngine` (screen incremental region OCR + camera text-presence gate + explicit `UNAVAILABLE` failure status).
- `routing.py` — Deterministic `PerceptionRouter` (`PerceptionPlan`) and `QuestionDependencyRouter` (non-blocking voice routing).
- `workers.py` — `AsyncPerceptionPipeline` with bounded latest-frame-wins backpressure.
- `state.py` — `FreshnessManager` and `ObservedStateAggregator` (rejects out-of-order/stale observations, resets on source switch, never copies `ExpectedState` into `ObservedState`).
- `service.py` & `router.py` — `AdaptivePerceptionService` and FastAPI routes under `/api/v1/perception/*`.

## API Endpoints

- `GET /api/v1/perception/health`
- `POST /api/v1/perception/plan`
- `POST /api/v1/perception/route-question`
- `POST /api/v1/perception/observe-frame`
- `GET /api/v1/perception/state/{session_id}`
- `DELETE /api/v1/perception/session/{session_id}`

## Architecture Diagram

See [graph-7.9.png](file:///c:/Users/sahai/Desktop/GenAI%20proj/HunarVerse%20AI/docs/graphs/graph-7.9.png) and [graph-7.9.dot](file:///c:/Users/sahai/Desktop/GenAI%20proj/HunarVerse%20AI/docs/graphs/graph-7.9.dot).

## Remaining Work / Scope Boundary

- Native Android (ML Kit) and iOS (Apple Vision) adapters are defined only as shared contracts (`SourceType` + `VisualFrame`); no native mobile build is claimed complete.
- Module 08 has **not** been started pending developer verification.
