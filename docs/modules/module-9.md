# Module 09 — Dynamic Skill-Agnostic Perception, Verification Generalization and Capability Expansion Engine

> **Status:** Implemented & Tested (Additive layer; `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false` by default)
> **Protected Baseline:** [module-9-protected-baseline.md](../decisions/module-9-protected-baseline.md)
> **Architecture Graph:** [graph-9.dot](../graphs/graph-9.dot) | [graph-9.png](../graphs/graph-9.png)

## 1. Key Components (`backend/app/modules/m09_skill_generalization/`)

- `config.py` / `enums.py` / `schemas.py` — Feature flag (`DYNAMIC_SKILL_GENERALIZATION_ENABLED=false`), `ExecutionMode` (`existing`, `experimental_generalized`, `shadow_evaluation`, `validated_generalized`), `FeatureCategory`, `CapabilityStatus`, `PerceptionPipelinePlan`, `GeneralizedPlanBundle`.
- `discovery/feature_discovery_engine.py` — Discovers observable feature requirements (`contour`, `circularity`, `polygon_corners`, `corner_alignment`, `dominant_orientation`, `bilateral_symmetry`, `color_regions`, `physical_scale_measurement`) and unobservable properties without skill-name branching.
- `discovery/feature_dependency_graph.py` — Builds and validates typed DAGs (missing dependencies & circular cycle detection via Kahn's sort).
- `capabilities/capability_index.py` — Searchable local CPU OpenCV capability metadata (`cv.quality_assessor`, `cv.adaptive_threshold`, `cv.contour_extractor`, `cv.polygon_corner_extractor`, `cv.alignment_geometry`, `cv.color_region_extractor`, `cv.handwriting_features`).
- `capabilities/capability_gap_analyzer.py` — Classifies each feature honestly (`DIRECTLY_SUPPORTED`, `SUPPORTED_BY_TOOL_COMPOSITION`, `SUPPORTED_WITH_CALIBRATION`, `UNOBSERVABLE_WITH_CURRENT_SENSORS`, `REQUIRES_NEW_TOOL`, etc.) and emits offline `NOT_APPROVED` expansion proposals.
- `planning/pipeline_generator.py` — Dynamically composes deduplicated local CPU OpenCV tool pipelines with typed `OperationDependency` edges.
- `planning/mathematical_strategy_generator.py` — Reuses frozen Module 08 `VerificationPlan` and allowlisted loss DSL (`circularity_loss`, `boolean_mismatch`, `normalized_abs_error`, `angular_deviation`).
- `validation/pipeline_validator.py` — Enforces allowlisted tool IDs, operation budgets, dependency ordering, zero unauthorized cloud leakage, and Module 08 DSL validity.
- `caching/generalized_plan_cache.py` — Per-learner versioned plan cache invalidated on `expected_state_version`, `source_evidence_version`, or `tool_registry_version` drift.
- `execution/perception_pipeline_executor.py` — Bounded CPU OpenCV execution producing real observed features and normalized localized bounding boxes.
- `service.py` / `router.py` — `SkillGeneralizationService` delegating final scoring to frozen `AMVEService.execute_plan()` + FastAPI routes under `/api/v1/m09/*`:
  - `GET /api/v1/m09/status`
  - `GET /api/v1/m09/capabilities`
  - `POST /api/v1/m09/prepare-plan`
  - `POST /api/v1/m09/execute-frame`

## 2. Known Limitations

- Feature discovery uses deterministic regex cues over objective text (optional LLM strategy selection for ambiguous resources is deferred).
- OpenCV extractors assume sufficient foreground/background contrast without heavy background clutter or hand occlusion.
- Calibrated mm/cm measurement and non-visual tactile/internal properties are honestly flagged unsupported without calibration or extra sensors.
- `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false` protects existing handwriting, camera, digital, and voice routes until developer promotes it.
