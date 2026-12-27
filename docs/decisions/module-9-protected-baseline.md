# Module 09 — Protected Baseline Inventory

> **Status:** Active Protected Baseline (Do NOT modify, rewrite, or bypass)
> **Feature Flag Default:** `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false`

## 1. Protected Live Handwriting & Camera Verification Path

| Component | File Path | Key Functions / Routes | Runtime Role |
|---|---|---|---|
| Camera Test UI | `backend/app/modules/m08_skill_verification/camera_test.html` | `GET /api/v1/amve/camera-test` | Webcam `getUserMedia`, ROI guide box, SVG overlay, auto shape check, push-to-talk mic calling `/api/v1/demo/ask-live` |
| AMVE HTTP API | `backend/app/modules/m08_skill_verification/router.py` | `execute_verification_frame`, `execute_verification_plan`, `list_verification_tools`, `list_math_operations`, `get_template_plan` | Decodes camera ROI, invokes OpenCV extractors, executes validated Module 08 plan |
| Physical Perception | `backend/app/modules/m08_skill_verification/perception.py` | `assess_physical_frame_quality`, `extract_circle_features`, `extract_handwriting_a_features` | CPU OpenCV blur/brightness check, contour circularity, structural `A` crossbar/aspect extractor |
| AMVE Executor | `backend/app/modules/m08_skill_verification/service.py` | `AMVEService.execute_plan` | Deterministic validation, critical constraint override, normalized loss DSL, localization, Hinglish feedback |
| Loss DSL | `backend/app/modules/m08_skill_verification/loss_dsl.py` | `validate_verification_plan`, `evaluate_component_loss`, `evaluate_constraint`, `calculate_composite_loss` | Safe allowlisted evaluation (zero `eval`/`exec`), missing evidence never zero-loss |
| Tool Registry | `backend/app/modules/m08_skill_verification/tool_registry.py` | `VerificationToolRegistry` | 4 CV tool specs + 7 allowlisted math ops |

## 2. Protected Digital Screen-Understanding & Voice Path

| Layer | Protected Files |
|---|---|
| Vision & Grounding | `backend/app/providers/sarvam/gemma_vision_provider.py`, `box_snapper.py`, `WinOCR`, `LatestFrameStore`, `VisualObservationCache`, `GemmaBudgetGuard` |
| Live Tutor & Voice | `backend/app/modules/m07_5_demo/router.py` (`POST /api/v1/demo/ask-live`), `m07_7_realtime_tutor/`, `m07_8_live_conversation/`, `m07_9_perception/`, `m07_10_visual_teaching/`, `m07_11_screen_understanding/` |
| Desktop Companion | `desktop-companion/main.js`, `overlay.js`, `annotation-overlay.js`, `annotation-overlay.html` |
| Infrastructure | Neon PostgreSQL, `pgvector 0.8.7`, `PgVectorStore`, Neo4j AuraDB |

## 3. Known Limitations of Protected Baseline

- `extract_handwriting_a_features` is a structural OpenCV prototype (checks crossbar presence & relative height assuming learner is attempting `A`), not a general neural EMNIST classifier.
- `cv.stitch_segmenter` expects pre-extracted stitch segments/angles; pixel-to-mm calibration and thread tension are unobservable from uncalibrated RGB.
- Module 09 introduces **zero** additional background Gemma calls and keeps `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false` by default.
