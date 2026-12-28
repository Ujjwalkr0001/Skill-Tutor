
# HunarVerse AI — Module 10

## Autonomous Multimodal Learning Experience Compiler (AMLEC)

### Intelligent Resource Discovery, Adaptive Expected Outcome Generation, Dynamic Mathematical Verification Planning and Precompiled Real-Time Teaching

---

## 1. Project Context

HunarVerse AI is a personalized multimodal AI tutor designed to teach digital, technical, linguistic, and physical skills using educational resources, live camera observations, screen sharing, microphone input, mathematical verification, visual annotations, and native-language voice guidance.

The ultimate objective is to allow a learner to specify any learning goal without necessarily knowing which educational resources, tools, or learning roadmap are required.

The system should autonomously discover appropriate learning resources, understand the skill, construct a personalized curriculum, acquire multimodal reference evidence, determine how correct performance should be verified, prepare executable verification strategies, and teach the learner through a closed-loop real-time learning experience.

The developer has completed Modules 01–09.

The existing live camera tutor can reportedly recognize correct and incorrect handwriting.

Module 09 introduced:

- Dynamic feature discovery.
- Feature dependency graphs.
- Capability discovery.
- Capability gap analysis.
- Dynamic perception pipeline generation.
- Mathematical strategy composition.
- Existing Module 08 verification executor integration.
- Versioned plan caching.
- Local OpenCV-based perception.
- Generalized verification endpoints.
- Disabled-by-default generalized execution.

The reported Module 09 implementation passed 15 tests.

However, the current implementation has important limitations:

- Feature discovery relies primarily on deterministic regex patterns.
- Available perception capabilities are predominantly geometric and image-based.
- Actual reference-artifact-to-observation comparison is not established.
- Audio-based and temporal verification are not established.
- Held-out evaluation is limited to relatively simple geometric tasks.
- Complete generalized live teaching has not been demonstrated.
- Capability expansion currently produces proposals rather than validated new executable capabilities.
- Live performance regression protection has not been conclusively demonstrated.

Module 10 must address these limitations through an additive architecture.

Inspect the actual repository before implementation. Do not assume that every capability described in earlier module prompts exists.

---

## 2. Primary Objective

Implement a Learning Experience Compiler that converts:

```text
Learning Goal
    +
Learner Knowledge and Preferences
    +
User-Provided or Automatically Discovered Resources
```

Into:

```text
Validated Personalized Curriculum
    +
Multimodal Expected Outcomes
    +
Actual Reference Artifacts
    +
Precomputed Expected Features
    +
Executable Perception Pipelines
    +
Validated Mathematical Loss Functions
    +
Correctness Evaluation Policies
    +
Error Localization Strategies
    +
Corrective Feedback Policies
    +
Prepared Real-Time Teaching Context
```

The LLM must perform intelligent planning during preprocessing.

The real-time teaching system must execute prepared plans rather than repeatedly asking an LLM to rediscover how a skill should be evaluated.

The system must be skill-agnostic and modality-aware.

It must not assume that all skills require images, all skills require audio, or all skills can be evaluated using the same loss function.

---

## 3. Mandatory Regression Protection

This is the highest-priority implementation constraint.

Preserve the current working handwriting, camera, digital tutoring, and voice capabilities.

### Protected components

- Module 08 existing handwriting and physical verification.
- Module 09 existing geometric verification.
- Existing camera capture pipeline.
- Existing Gemma 4 screen-understanding integration.
- GemmaBudgetGuard.
- LatestFrameStore.
- VisualObservationCache.
- Existing frame hashing and caching.
- WinOCR.
- box_snapper.py.
- Existing HIGHLIGHT + SAY response format.
- Existing Electron desktop overlay.
- Existing camera SVG annotation renderer.
- Existing annotation lifecycle and tracking.
- Saaras v4 STT.
- Bulbul v4 Flash WebSocket TTS.
- Existing Web Audio VAD.
- SpeechArbiter.
- Existing interruption and barge-in handling.
- Existing persistent HTTP clients.
- Neon PostgreSQL and PgVectorStore.
- Neo4j.
- Existing resource ingestion.
- Existing learner profile and curriculum services.

Do not rewrite protected components.

Use adapters, dependency injection, compatible schema extensions, and new isolated services.

Preserve the current default configuration:

```env
DYNAMIC_SKILL_GENERALIZATION_ENABLED=false
GENERALIZATION_EXECUTION_MODE=existing
```

Introduce:

```env
LEARNING_EXPERIENCE_COMPILER_ENABLED=false
AUTONOMOUS_RESOURCE_DISCOVERY_ENABLED=false
MULTIMODAL_REFERENCE_VERIFICATION_ENABLED=false
```

These flags must remain disabled for existing production sessions until acceptance criteria pass and the developer approves activation.

The existing live handwriting path must not be routed through an unvalidated replacement.

---

## 4. Preimplementation Audit and Baseline

Before implementation:

1. Inspect the actual Modules 01–09 implementation.
2. Identify existing working handwriting and camera execution routes.
3. Identify existing mathematical tools and loss DSL.
4. Inspect existing reference artifact and ExpectedState schemas.
5. Inspect Module 04 multimodal ingestion.
6. Inspect Module 05 knowledge processing.
7. Inspect Module 06 procedural knowledge graph.
8. Inspect Module 07 curriculum generation.
9. Inspect Module 09 capability registry and pipeline execution.
10. Identify reusable functions and missing capabilities.
11. Create a recoverable Git checkpoint without overwriting developer changes.
12. Run the existing regression suite.

Record actual baseline measurements for:

- Correct and incorrect handwriting.
- Existing camera feedback.
- Existing annotations.
- Existing PowerPoint or Excel interaction.
- Voice response latency.
- Gemma request counts.
- CPU and memory usage.
- p50 and p95 latency.

Use actual live demonstrations where possible.

If live hardware or credentials are unavailable, explicitly document the limitation. Do not report mock results as live verification.

Save:

```text
docs/decisions/module-10-protected-baseline.md
docs/evaluations/module-10-preimplementation-baseline.md
```

---

## 5. Core Architectural Principle

Separate the system into two execution environments.

### A. Offline Learning Experience Compilation

Responsible for:

- Learning goal understanding.
- Resource discovery.
- Resource evaluation.
- Multimodal ingestion.
- Curriculum planning.
- Expected outcome modality selection.
- Reference artifact extraction.
- Reference feature extraction.
- Capability discovery.
- Perception pipeline planning.
- Mathematical strategy planning.
- Loss function composition.
- Threshold validation.
- Error localization planning.
- Feedback strategy preparation.
- Executable learning package generation.

### B. Online Real-Time Teaching Runtime

Responsible for:

- Receiving actual camera, screen, or microphone observations.
- Loading prepared learning packages.
- Executing registered perception operations.
- Extracting observed features.
- Aligning expected and observed representations.
- Executing prepared mathematical functions.
- Evaluating correctness.
- Localizing mistakes.
- Publishing existing annotation events.
- Publishing existing voice feedback.
- Observing learner corrections.
- Updating learning evidence.

Do not run the complete offline planning workflow during each learner interaction.

---

## 6. Autonomous Learning Goal Understanding

Create a structured LearningGoal specification.

The learner may provide only a natural-language goal, such as:

```text
I want to learn embroidery.
```

Or:

```text
I want to learn conversational French.
I understand Hindi.
I am a complete beginner.
I can study for 30 minutes every day.
```

Extract:

- Target skill.
- Desired competency.
- Existing knowledge.
- Preferred teaching language.
- Preferred resource language.
- Available learning time.
- Learning preferences.
- Available devices.
- Available observation modalities.
- Practical learning environment.
- Accessibility requirements.
- Desired depth.
- Relevant constraints.

Reuse existing LearnerContext and learner profile services.

Distinguish:

- Self-reported knowledge.
- Previously verified mastery.
- Unknown knowledge.
- Explicit learner preferences.
- Inferred preferences.

Do not treat self-reported knowledge as verified mastery.

When the personal knowledge graph does not contain sufficient evidence, prepare an initial diagnostic assessment rather than assuming expertise.

---

## 7. Learning Resource Acquisition Modes

Support three modes:

```text
USER_PROVIDED_RESOURCES
AUTONOMOUS_RESOURCE_DISCOVERY
HYBRID_RESOURCE_DISCOVERY
```

### User-provided resources

Reuse the existing resource ingestion pipeline.

Do not search unnecessarily when the provided resources already contain sufficient teaching and verification evidence.

### Autonomous resource discovery

When the learner does not provide resources, automatically discover appropriate resources based on the learning goal.

### Hybrid resource discovery

When provided resources contain missing concepts, inadequate demonstrations, or insufficient verification evidence, discover supplementary resources.

All modes must converge into the existing resource management and ingestion pipeline.

---

## 8. Search Provider Architecture

Implement an extensible search provider interface.

Potential providers:

- Tavily Search.
- YouTube Data API.
- Brave Search or another approved search provider.
- Approved educational repositories.
- Approved open educational resource collections.
- Existing local resource library.

Verify actual API availability, authentication requirements, quotas, licensing, and costs before integration.

Do not invent API endpoints or free-tier limits.

Use existing provider configuration patterns.

Do not introduce mandatory paid services.

Search provider operations should support:

```text
search_web()
search_documents()
search_videos()
search_images()
search_audio_resources()
get_resource_metadata()
```

Not every provider must support every operation.

Expose provider capability metadata.

Distinguish resource discovery from actual media acquisition.

A public YouTube link does not automatically authorize video downloading, transcript extraction, or unrestricted media reuse.

Use permitted acquisition methods and existing resource policies.

---

## 9. Intelligent Multilingual Search Planning

Use an existing verified Sarvam LLM or another explicitly configured provider to generate structured search plans.

The search planner must consider:

- Target skill.
- Learner proficiency.
- Teaching language.
- Resource language.
- Practical demonstrations.
- Required competencies.
- Required reference modalities.
- Resource accessibility.
- Missing evidence.
- Source reliability.

For example, for embroidery:

```text
Beginner running stitch tutorial Hindi close-up
Running stitch intermediate step photographs
Correct stitch spacing reference examples
Embroidery practice patterns beginner PDF
```

For French pronunciation:

```text
Beginner French pronunciation native speaker audio
French nasal vowel pronunciation examples
French phoneme reference recordings
Beginner French minimal pair listening exercises
```

These are examples only.

Do not hardcode skill-specific search query templates as the primary strategy.

The LLM should dynamically generate queries from the learning objective and evidence requirements.

Execute independent searches concurrently within configured provider limits.

---

## 10. Resource Quality and Verification Evidence Ranking

Implement a resource evaluation engine.

Evaluate each resource according to:

- Learning goal relevance.
- Source reliability.
- Educational accuracy.
- Difficulty suitability.
- Language suitability.
- Concept coverage.
- Procedural coverage.
- Practical demonstration quality.
- Verification evidence coverage.
- Media accessibility.
- Licensing and permitted use.
- Extraction feasibility.
- Image or audio quality.
- Duplication.
- Contradictions.
- Safety limitations.

A highly relevant resource may still be unsuitable for practical verification.

For example:

An embroidery PDF containing only textual instructions may support conceptual teaching but may not provide sufficient visual reference evidence.

A French vocabulary list may support vocabulary learning but may not support pronunciation assessment.

Keep separate scores for:

```text
teaching_coverage_score
verification_evidence_score
source_reliability_score
learner_suitability_score
acquisition_feasibility_score
```

Do not hide mandatory eligibility failures inside a weighted aggregate score.

---

## 11. Iterative Coverage-Driven Resource Discovery

Implement a bounded iterative discovery workflow.

```text
Discover Initial Resources
    |
Evaluate and Select Resources
    |
Extract Concepts and Demonstrations
    |
Identify Curriculum Coverage Gaps
    |
Identify Verification Evidence Gaps
    |
Generate Targeted Search Queries
    |
Discover Supplementary Resources
```

Maintain separate coverage matrices for:

- Concepts.
- Procedures.
- Practical tasks.
- Intermediate states.
- Final expected outcomes.
- Required reference modalities.
- Required measurable features.
- Assessment criteria.

Stop searching when:

- Required coverage is sufficient.
- Search budget is exhausted.
- Maximum search rounds are reached.
- No meaningful new evidence is discovered.
- Required evidence cannot be acquired legally or reliably.

Do not create unbounded autonomous search loops.

Cache search results and deduplicate resources before ingestion.

---

## 12. LLM-Based Curriculum Planning

Reuse and extend the existing Module 07 curriculum engine.

The LLM should understand the discovered resources and propose:

```text
Skill
    -> Competency
        -> Module
            -> Lesson
                -> Practical Task
                    -> Practical Step
```

Each learning unit must contain:

- Learning objective.
- Required concepts.
- Prerequisites.
- Relevant resource evidence.
- Explanation strategy.
- Practical demonstration.
- Expected learning outcome.
- Intermediate expected outcomes.
- Practical exercises.
- Assessment requirements.
- Common mistakes.
- Required verification evidence.
- Estimated effort.
- Known limitations.

Use the existing procedural knowledge graph to validate dependencies.

Use deterministic graph algorithms such as NetworkX topological sorting to sequence prerequisite-dependent concepts.

Do not let the LLM create invalid prerequisite cycles.

Personalize the roadmap using existing learner mastery evidence and preferences.

Do not duplicate the existing curriculum engine.

---

## 13. Adaptive Expected Outcome Planner

This is a critical new component.

For every assessable learning objective, determine which reference representation is necessary to evaluate actual learner performance.

The expected outcome must not be restricted to textual descriptions.

Supported modalities include:

```text
TEXT
IMAGE
IMAGE_SEQUENCE
VIDEO
AUDIO
PHONETIC_SEQUENCE
GEOMETRIC_FEATURES
BODY_LANDMARKS
OBJECT_RELATIONSHIPS
TEMPORAL_ACTION_SEQUENCE
STRUCTURED_UI_STATE
FUNCTIONAL_STATE
CODE
TEST_CASES
MATHEMATICAL_CONSTRAINTS
MULTIMODAL_COMBINATION
```

The LLM must determine:

1. What constitutes correct performance?
2. Which aspects must be observed?
3. Which reference modalities provide necessary evidence?
4. Which reference modalities are unnecessary?
5. Which intermediate states must be captured?
6. Which variations should be accepted?
7. Which criteria are critical?
8. Which properties cannot be observed with current sensors?
9. Which additional evidence must be acquired?
10. Which perception and mathematical capabilities are required?

Do not acquire every possible modality for every lesson.

Select only modalities that contribute meaningfully to teaching or verification.

### Example

For a pronunciation objective:

- Reference audio may be necessary.
- Expected phonemes may be necessary.
- Reference images may be unnecessary.

For a drawing objective:

- Reference image may be necessary.
- Geometric features may be necessary.
- Reference audio may be unnecessary.

For a coding objective:

- Expected functional behavior and test cases may be sufficient.
- Reference images may be unnecessary.

For an action-sequence objective:

- A single final image may be insufficient.
- Intermediate frames or temporal reference video may be required.

---

## 14. Reference Evidence Acquisition Planner

After selecting required modalities, generate an evidence acquisition plan.

For each reference artifact, identify:

- Source resource.
- Required modality.
- Relevant section.
- Page number.
- Video timestamp or time interval.
- Audio interval.
- Required region of interest.
- Learning objective.
- Practical step.
- Extraction method.
- Required quality.
- Licensing status.
- Expected educational role.

Example:

```json
{
  "learning_objective": "Produce a consistent visible running stitch",
  "required_artifacts": [
    {
      "modality": "IMAGE",
      "purpose": "Correct final stitch geometry",
      "source_type": "VIDEO",
      "extraction_method": "SELECT_VALIDATED_REFERENCE_FRAME"
    },
    {
      "modality": "IMAGE_SEQUENCE",
      "purpose": "Intermediate stitch completion states",
      "source_type": "VIDEO",
      "extraction_method": "SELECT_PROCEDURAL_CHECKPOINTS"
    }
  ]
}
```

Actual timestamps must be derived from source evidence.

Do not invent timestamps, measurements, or artifact availability.

---

## 15. Adaptive Reference Extraction

Reuse Module 04 multimodal ingestion.

Extend existing extraction capabilities where necessary.

### Image reference extraction

Support:

- Images from authorized educational resources.
- PDF diagrams.
- Relevant screenshots.
- Cropped regions of interest.
- Correct final output examples.
- Intermediate procedural examples.

### Video reference extraction

Use existing FFmpeg and OpenCV infrastructure.

Support:

- Scene segmentation.
- Transcript-aligned frame selection.
- Relevant procedural checkpoint detection.
- Before-action states.
- During-action states.
- After-action states.
- Representative completed outcomes.
- Temporal reference clips.

Do not extract thousands of redundant frames unnecessarily.

Select frames according to learning relevance, visibility, quality, and procedural meaning.

### Audio reference extraction

Support:

- Native-speaker pronunciation examples.
- Relevant audio segments.
- Phoneme-level reference intervals where validated.
- Musical note and rhythm references.
- Acoustic demonstrations.

Preserve sample rate, duration, timestamps, source identity, and extraction metadata.

### Structured reference extraction

Support:

- Code examples.
- Test cases.
- Expected cell values.
- Mathematical constraints.
- Structured application states.
- Expected functional outputs.

All reference artifacts must retain provenance.

---

## 16. Reference Artifact Validation

Not every frame extracted from an instructional video represents correct performance.

A tutorial may intentionally demonstrate common mistakes.

A frame may show an incomplete action.

An audio clip may contain background noise or an incorrect pronunciation example.

Validate the educational role of each artifact.

Supported roles:

```text
CORRECT_REFERENCE
ACCEPTABLE_VARIATION
INTERMEDIATE_REFERENCE
ACTION_DEMONSTRATION
INCORRECT_EXAMPLE
COMMON_MISTAKE
CORRECTIVE_DEMONSTRATION
CONTEXT_ONLY
UNCERTAIN_REFERENCE
```

Use source context, captions, transcripts, procedural information, and multimodal reasoning where available.

Do not use incorrect examples as correct references.

Do not treat AI-generated reference images or synthetic audio as authoritative ground truth unless independently validated for the learning objective.

Maintain source evidence, extraction confidence, and validation status.

---

## 17. Multimodal Expected Outcome Contract

Extend existing ExpectedState and ReferenceArtifact schemas compatibly.

Suggested structure:

```python
class MultimodalExpectedOutcome(BaseModel):
    outcome_id: str
    version: int

    learning_objective_id: str
    task_id: str
    step_id: str

    required_modalities: list[str]

    reference_artifact_ids: list[str]
    intermediate_reference_ids: list[str]

    expected_feature_ids: list[str]
    success_criteria_ids: list[str]

    acceptable_variation_ids: list[str]

    reference_extraction_plan_id: str
    reference_perception_plan_id: str
    observation_perception_plan_id: str

    alignment_plan_id: str
    verification_plan_id: str
    loss_function_plan_id: str

    error_localization_plan_id: str
    feedback_policy_id: str

    source_evidence_ids: list[str]

    readiness_status: str
    validation_status: str

    limitations: list[str]
```

Adapt to actual existing schemas.

Store media through authorized artifact storage references.

Do not store large raw video or audio payloads inside graph nodes unnecessarily.

Version references and expected features.

Maintain learner isolation and source permissions.

---

## 18. Fix Module 09 Feature Discovery Limitations

The existing regex-based feature discovery must not remain the primary intelligence for unfamiliar learning objectives.

Preserve it as an optional deterministic fast path.

Introduce an LLM-driven structured feature discovery layer.

The LLM must receive:

- Learning objective.
- Expected outcome.
- Relevant resource evidence.
- Reference artifact metadata.
- Actual reference artifacts when supported and authorized.
- Existing feature categories.
- Available tool capabilities.
- Supported modalities.
- Known limitations.

The LLM should propose:

- Required semantic features.
- Required measurable features.
- Feature dependencies.
- Required perception operations.
- Required mathematical operations.
- Critical constraints.
- Acceptable variations.
- Required alignment.
- Error localization requirements.
- Missing capabilities.

Use structured output validation.

Reject unsupported or malformed proposals.

The LLM may propose a feature that is not currently supported, but the system must classify it as a capability gap rather than pretending it can extract that feature.

Do not require exact keyword matches to discover relevant features.

Test semantically equivalent objectives expressed using different wording.

---

## 19. Intelligent Tool Discovery and Tool-Calling Interface

Expose approved tools to the LLM through a structured registry.

The LLM must be able to inspect:

- Tool name.
- Description.
- Mathematical purpose.
- Supported modalities.
- Required input.
- Produced output.
- Parameter schema.
- Units.
- Coordinate system.
- Calibration requirements.
- Computational cost.
- Supported localization.
- Known limitations.
- Validation status.

Example tools:

```text
extract_contours
extract_polygon_corners
extract_body_landmarks
extract_audio_features
align_feature_sequences
calculate_euclidean_distance
calculate_angular_deviation
calculate_shape_distance
calculate_phoneme_error_rate
calculate_pitch_deviation
calculate_symmetry_loss
calculate_temporal_alignment_loss
```

Only expose tools that are actually implemented and validated.

Do not expose hypothetical functions as executable capabilities.

Support planning-time tool calls for:

- Inspecting reference artifacts.
- Extracting sample features.
- Testing candidate measurements.
- Comparing candidate strategies.
- Validating output schemas.
- Estimating computational cost.

Do not expose unrestricted Python execution, shell access, arbitrary filesystem access, or uncontrolled package installation to the runtime LLM.

---

## 20. Expand the Multimodal Tool Registry

Reuse Module 08 and Module 09 registries.

Extend them with modality-specific capability groups.

### A. Visual perception

Potential libraries:

- OpenCV.
- NumPy.
- scikit-image.
- MediaPipe.
- ONNX Runtime.
- Approved lightweight detection or segmentation models.

Capabilities may include:

- Contour extraction.
- Connected components.
- Skeletonization.
- Landmark extraction.
- Corner detection.
- Line detection.
- Shape descriptors.
- Color segmentation.
- Object detection.
- Object tracking.
- Optical flow.
- Pose estimation.
- Perspective correction.
- Region-of-interest extraction.

### B. Acoustic perception

Potential libraries:

- NumPy.
- SciPy.
- Librosa.
- SoundFile.
- Approved CPU-compatible acoustic models.
- Approved phoneme recognition models.
- Approved forced-alignment tools.

Capabilities may include:

- Audio quality assessment.
- Resampling.
- Voice activity segmentation.
- MFCC extraction.
- Log-mel spectrogram extraction.
- Fundamental frequency estimation.
- Rhythm and onset extraction.
- Phoneme probability estimation.
- Forced alignment.
- Acoustic feature alignment.

### C. Temporal perception

Capabilities may include:

- Action state segmentation.
- Temporal event extraction.
- Landmark trajectories.
- Motion direction.
- Relative movement.
- Sequence alignment.
- Action completion evidence.

### D. Structured and functional verification

Capabilities may include:

- Formula parsing.
- Structured state comparison.
- Boolean constraints.
- AST analysis.
- Unit test evaluation in an approved isolated environment.
- Expected value comparison.
- Logical correctness checks.

Do not install every listed library.

Inspect existing dependencies and choose only those required for the initial validated demonstrations.

Verify CPU feasibility, licensing, model availability, and actual performance.

---

## 21. Reference Feature Precomputation

For each validated reference artifact, execute the selected reference perception pipeline during preprocessing.

For example:

```text
Reference Image
    |
ROI Extraction
    |
Perspective Normalization
    |
Object or Region Segmentation
    |
Contour and Landmark Extraction
    |
Expected Feature Representation
```

Or:

```text
Reference Audio
    |
Audio Normalization
    |
Phonetic Representation
    |
Acoustic Feature Extraction
    |
Temporal Alignment
    |
Expected Acoustic Feature Representation
```

Store:

- Feature identifiers.
- Feature values.
- Feature types.
- Units.
- Coordinate systems.
- Reference artifact IDs.
- Extraction method.
- Tool versions.
- Model versions.
- Calibration information.
- Quality measurements.
- Limitations.

Expected features must originate from actual reference artifacts or explicitly validated criteria.

Do not let the LLM invent numerical measurements from visual descriptions.

Precompute expensive reference features once.

Reuse them across learner attempts when the reference and plan versions remain compatible.

---

## 22. Dynamic Observation Perception Pipeline

Generate a compatible pipeline for extracting observed learner features.

Reference and observation pipelines do not necessarily need identical preprocessing.

For example:

- A clean reference image may require minimal segmentation.
- A live camera image may require background removal, perspective correction, and tracking.

However, their resulting features must be comparable.

Validate:

- Feature semantics.
- Units.
- Coordinate systems.
- Feature correspondence.
- Required modalities.
- Temporal representation.
- Calibration compatibility.

The system must not compare incompatible feature vectors merely because they have the same dimensions.

Use the existing Module 09 pipeline generator and executor.

Extend supported operation types where required.

---

## 23. Dynamic Alignment Strategy Planning

The LLM must determine which alignment operations are appropriate for the learning objective.

Potential alignment strategies:

### Visual alignment

- Translation normalization.
- Scale normalization.
- Rotation normalization.
- Perspective rectification.
- Landmark correspondence.
- Contour correspondence.
- Object correspondence.
- Region matching.

### Audio alignment

- Sample rate normalization.
- Voice activity segmentation.
- Phoneme alignment.
- Dynamic Time Warping.
- Acoustic sequence alignment.

### Temporal alignment

- Action phase correspondence.
- Event sequence alignment.
- Landmark trajectory alignment.
- Duration normalization where appropriate.

### Structured alignment

- Field correspondence.
- Object identity correspondence.
- Variable or cell correspondence.
- Semantic state mapping.

Do not normalize away the property being assessed.

For example:

If the objective is correct orientation, rotation normalization must not eliminate orientation errors.

If the objective is accurate rhythm, temporal alignment must not remove meaningful rhythm deviations.

If the objective requires absolute physical dimensions, scale normalization alone is insufficient.

---

## 24. Dynamic Mathematical Verification Strategy

The LLM must plan how expected and observed features should be compared.

Reuse the existing Module 08 mathematical loss executor.

General formulation:

```text
E = expected feature representation
O = observed feature representation

L_s(E, O) = Σ w_i × l_i(E_i, O_i)
```

Each loss component must specify:

- Expected feature.
- Observed feature.
- Mathematical operation.
- Input dimensions.
- Units.
- Normalization method.
- Valid numerical range.
- Weight.
- Criticality.
- Threshold.
- Missing evidence policy.
- Acceptable variations.
- Error localization mapping.
- Source or validation evidence.

Do not assume all objectives require a scalar composite loss.

Some objectives require:

- Boolean correctness.
- Critical constraint satisfaction.
- Functional test results.
- Multi-dimensional error vectors.
- Sequence correctness.
- Semantic equivalence.
- A combination of these methods.

Preserve separate component-level results.

---

## 25. High-Performance Mathematical Tool Library

Implement reusable mathematical operations using efficient Python libraries.

Prefer:

- NumPy vectorized operations.
- SciPy optimized algorithms.
- OpenCV optimized native operations.
- Existing ONNX Runtime CPU inference.
- Efficient batched operations.

Potential mathematical tools:

```text
absolute_error
relative_error
squared_error
euclidean_distance
manhattan_distance
cosine_distance
angular_deviation
ratio_deviation
intersection_over_union
dice_distance
chamfer_distance
hausdorff_distance
point_to_curve_distance
contour_distance
symmetry_deviation
circularity_deviation
curvature_deviation
coefficient_of_variation
sequence_edit_distance
phoneme_error_rate
dynamic_time_warping
pitch_deviation
rhythm_deviation
boolean_mismatch
range_violation
functional_test_failure
```

Use existing implementations where available.

Avoid unnecessary Python loops for large numeric arrays.

Use vectorization when appropriate.

Precompute reusable reference quantities.

Avoid repeated array conversions and image decoding.

Use bounded input sizes for expensive algorithms.

Benchmark before introducing additional optimization libraries such as Numba.

Do not introduce unnecessary dependencies or compilation overhead.

---

## 26. Dynamic Mathematical Function Composition

The LLM must be able to compose registered mathematical operations into new executable strategies.

For example:

```json
{
  "operations": [
    {
      "id": "length_deviation",
      "tool": "relative_error",
      "inputs": {
        "expected": "$expected.stitch_lengths",
        "observed": "$observed.stitch_lengths"
      }
    },
    {
      "id": "alignment_deviation",
      "tool": "point_to_curve_distance",
      "inputs": {
        "points": "$observed.stitch_endpoints",
        "curve": "$expected.reference_path"
      }
    }
  ]
}
```

Use the existing allowlisted loss DSL.

Support typed operation graphs.

Validate dependencies, input shapes, units, output types, numerical ranges, and resource requirements.

Do not execute unrestricted LLM-generated Python.

### Capability expansion levels

Level 1:

Use an existing validated mathematical operation.

Level 2:

Compose multiple existing validated operations into a new strategy.

Level 3:

Propose a new mathematical operation or perception capability.

Level 3 proposals must remain disabled until:

- The developer approves the capability.
- The implementation is reviewed.
- Mathematical correctness is tested.
- Numerical stability is tested.
- Runtime performance is measured.
- The capability is registered.

The LLM can design new strategies without being granted unrestricted code execution.

---

## 27. Loss Function and Threshold Calibration

The LLM must not arbitrarily invent authoritative thresholds.

Thresholds and weights must originate from:

- Explicit educational standards.
- Source-stated tolerances.
- Expert-validated criteria.
- Empirically calibrated examples.
- Clearly marked provisional hypotheses.

Where sufficient data exists, support:

- Grid search.
- Random search.
- SciPy optimization.
- Optional approved optimization libraries.

Potential optimization objective:

```text
J =
    alpha × false_acceptance_rate
  + beta × false_rejection_rate
  + gamma × execution_latency
  + delta × computational_cost
```

Keep calibration data separate from held-out evaluation data.

Do not claim that a selected strategy is globally optimal.

Do not treat a single correct reference as the complete space of valid outcomes.

Do not penalize acceptable stylistic, physical, or pronunciation variations.

Critical failures must not be hidden by low aggregate loss.

Missing required evidence must not be assigned zero loss.

---

## 28. Semantic and Mathematical Hybrid Verification

Some aspects of skill correctness cannot be reduced to simple geometric or acoustic measurements.

Support hybrid verification:

```text
Semantic Evidence
    +
Deterministic Feature Measurements
    +
Procedural Evidence
    +
Functional Evidence
```

A multimodal model may compare reference and learner artifacts when:

- Semantic reasoning is necessary.
- The configured provider supports the required modalities.
- Source and learner permissions allow the comparison.
- Existing API budget policies permit the call.

For example, a visual model may help determine whether the learner has produced the intended object.

Deterministic tools may then calculate alignment, spacing, geometry, or other measurable properties.

Do not ask the LLM to fabricate precise coordinates or numerical measurements.

Do not invoke a multimodal LLM on every camera frame.

If semantic evidence is unavailable, return an appropriate uncertain result rather than inventing correctness.

---

## 29. Dynamic Error Localization Strategy

During preprocessing, determine how each verification failure will be mapped back to learner-observable evidence.

For every loss component, prepare an ErrorLocalizationPlan.

Support:

### Spatial localization

- Bounding box.
- Point.
- Line.
- Polygon.
- Contour segment.
- Segmentation mask.
- Landmark.
- Measurement line.
- Correction vector.

### Temporal localization

- Audio time interval.
- Incorrect phoneme interval.
- Incorrect movement interval.
- Missing procedural event.
- Incorrect rhythm segment.

### Structured localization

- Spreadsheet cell.
- UI element.
- Formula component.
- Code line.
- AST node.
- Failed test case.
- Incorrect procedural step.

Every localized error must retain:

- Failed criterion.
- Expected value.
- Observed value.
- Measured deviation.
- Component loss.
- Relevant source artifact.
- Relevant observation.
- Spatial or temporal location.
- Localization confidence or validated status.
- Correction objective.

Do not fabricate geometry or timestamps when localization evidence is insufficient.

---

## 30. Precompiled Feedback Strategy

The LLM must determine during preprocessing how different categories of mistakes should be explained.

For each criterion, prepare:

- Common error types.
- Likely explanations.
- Correction instructions.
- Hint sequence.
- Reference demonstration to replay.
- Appropriate annotation type.
- Reverification requirements.
- Conditions requiring clarification.
- Conditions requiring a better camera or microphone observation.

Example:

```json
{
  "criterion_id": "visible_alignment",
  "error_type": "ALIGNMENT_DEVIATION",
  "localization_strategy": "OBSERVED_FEATURE_TO_REFERENCE_PATH",
  "annotation_type": "CORRECTION_ARROW",
  "feedback_template": "The highlighted section is deviating from the intended path.",
  "correction_objective": "Move subsequent work toward the reference path.",
  "reverification_trigger": "MEANINGFUL_OBSERVED_STATE_CHANGE"
}
```

Actual learner-facing feedback must be grounded in observed failures.

Do not present a predicted common mistake as an actual observed mistake.

Reuse existing native-language feedback interfaces.

Do not introduce mandatory LLM or translation calls for every simple correction.

Use precompiled feedback templates where sufficient.

Use existing authorized reasoning interfaces for genuinely novel explanations.

---

## 31. Compiled Learning Package

Create a versioned executable learning package for each assessable lesson or practical task.

Suggested structure:

```python
class CompiledLearningPackage(BaseModel):
    package_id: str
    version: int

    learner_id: str
    curriculum_id: str
    module_id: str
    lesson_id: str
    task_id: str

    learning_objectives: list[str]

    teaching_context_id: str

    expected_outcome_ids: list[str]
    reference_artifact_ids: list[str]
    precomputed_feature_ids: list[str]

    reference_perception_plan_ids: list[str]
    observation_perception_plan_ids: list[str]

    alignment_plan_ids: list[str]
    verification_plan_ids: list[str]
    loss_function_plan_ids: list[str]

    error_localization_plan_ids: list[str]
    feedback_policy_ids: list[str]

    action_completion_policy_ids: list[str]

    source_evidence_ids: list[str]

    required_capabilities: list[str]
    unresolved_capability_gaps: list[str]

    execution_budget: ComputeBudget

    readiness_status: str
    validation_status: str

    limitations: list[str]
```

Adapt to existing schemas.

The package must contain or reference everything necessary for the real-time tutor to execute the prepared learning experience.

Do not require the runtime tutor to reconstruct the entire verification strategy from raw educational documents.

---

## 32. Compilation Readiness Validation

A lesson must not be marked fully verification-ready merely because a curriculum and expected outcome description exist.

Validate:

- Learning objective coverage.
- Source evidence availability.
- Required reference artifacts.
- Reference quality.
- Reference educational role.
- Expected feature availability.
- Observation feature extractability.
- Tool availability.
- Mathematical strategy validity.
- Alignment compatibility.
- Threshold validation.
- Critical constraints.
- Error localization feasibility.
- Feedback policy availability.
- Execution budget.
- Sensor availability.

Use readiness statuses:

```text
DISCOVERY_PENDING
RESOURCE_ACQUISITION_PENDING
REFERENCE_EXTRACTION_PENDING
FEATURE_EXTRACTION_PENDING
VERIFICATION_PLANNING_PENDING
VALIDATION_PENDING
TEACHING_READY
VERIFICATION_READY
PARTIALLY_VERIFIABLE
REQUIRES_ADDITIONAL_EVIDENCE
REQUIRES_NEW_CAPABILITY
REQUIRES_CALIBRATION
REQUIRES_HUMAN_REVIEW
UNSUPPORTED
```

Distinguish conceptual teaching readiness from practical verification readiness.

If a lesson can be explained but cannot be reliably assessed, communicate that limitation.

Do not silently treat an unverified lesson as mastered.

---

## 33. Offline Compilation Workflow Using LangGraph

Use LangGraph for the bounded, stateful learning compilation workflow where appropriate.

Suggested nodes:

```text
understand_learning_goal
load_learner_context
resolve_resource_acquisition_mode
generate_search_plan
discover_resources
evaluate_resources
select_resources
ingest_resources
extract_competencies
generate_curriculum
discover_expected_outcome_modalities
plan_reference_acquisition
extract_reference_artifacts
validate_reference_artifacts
discover_required_features
resolve_tool_capabilities
analyze_capability_gaps
generate_reference_perception_plan
extract_expected_features
generate_observation_perception_plan
generate_alignment_strategy
generate_mathematical_strategy
generate_error_localization_strategy
generate_feedback_policy
validate_learning_package
persist_compiled_package
```

Conditional edges should support:

- Additional resource discovery.
- Missing reference evidence.
- Unsupported perception capabilities.
- Invalid generated plans.
- Missing calibration.
- Human review.
- Partial readiness.
- Successful compilation.

Use deterministic functions for ordinary processing.

Do not turn every operation into an LLM agent.

Use explicit retry limits, search budgets, and workflow termination conditions.

---

## 34. Compilation Persistence and Caching

Reuse Neon PostgreSQL, PgVectorStore, and existing Neo4j infrastructure.

Store:

- Learning goal versions.
- Curriculum versions.
- Reference artifact metadata.
- Expected features.
- Perception plans.
- Alignment plans.
- Verification plans.
- Mathematical strategy plans.
- Feedback policies.
- Compilation status.
- Validation evidence.
- Capability gaps.

Store procedural and conceptual relationships in the existing knowledge graph.

Use existing vector storage for semantic retrieval where useful.

Do not create another vector database.

Invalidate compiled packages when relevant dependencies change:

- Resource version.
- Learning objective.
- Curriculum version.
- Reference artifact.
- Tool version.
- Model version.
- Calibration.
- Success criterion.
- Verification policy.

Avoid recompiling unaffected lessons.

Allow reusable reference features and plans across authorized learners when appropriate, while preserving personal data isolation.

---

## 35. Lesson Preparation and Prefetching

Do not require every lesson in a large curriculum to be fully compiled before the learner can begin.

Support progressive compilation.

Prepare:

1. The current lesson.
2. The current practical task.
3. Required prerequisite assessments.
4. A bounded number of upcoming lessons.

Expose actual readiness to the learner.

Use low-priority background preparation only when sufficient computational and API budget is available.

Pause expensive preprocessing when it threatens existing live teaching performance.

Do not add background Gemma requests.

Do not load unnecessary models during live digital or handwriting sessions.

---

## 36. Real-Time Teaching Runtime Integration

Reuse the existing camera, microphone, screen, annotation, and voice services.

The live runtime should execute:

```text
Load Prepared Learning Package
    |
Receive Authorized Learner Observation
    |
Check Observation Quality and Freshness
    |
Execute Prepared Perception Pipeline
    |
Extract Observed Features
    |
Align Expected and Observed Features
    |
Execute Prepared Mathematical Operations
    |
Evaluate Critical Constraints
    |
Calculate Component Losses
    |
Evaluate Evidence Coverage
    |
Determine Correctness
    |
Localize Actual Errors
    |
Select Prepared Feedback Strategy
    |
Publish Existing Annotation and Voice Events
```

Do not regenerate the mathematical strategy during each frame.

Do not search for new resources during ordinary live verification.

Do not re-extract unchanged reference features.

If a genuinely unexpected condition occurs, return uncertainty or schedule offline replanning.

Preserve the existing real-time intervention policies.

---

## 37. Live Action Completion and Reverification

Correctness and action completion are separate concepts.

An incomplete action is not necessarily an incorrect action.

Preserve existing action lifecycle contracts.

Support:

- Not started.
- Action in progress.
- Completion candidate.
- Completed.
- Abandoned.
- Uncertain.

Do not issue premature corrective feedback merely because an intermediate state differs from the final reference.

Use intermediate reference states where necessary.

After feedback:

- Observe meaningful learner changes.
- Re-extract affected features.
- Recalculate affected loss components.
- Re-evaluate critical constraints.
- Update annotation geometry.
- Remove resolved error annotations.
- Acknowledge improvement.
- Progress only when supported by evidence.

Do not repeat identical feedback continuously.

Do not interrupt a learner who is already correcting the relevant mistake.

---

## 38. Mandatory Demonstration A — Reference-Based Visual Verification

Use an authorized educational resource containing an actual visual demonstration.

Choose a low-risk physical skill supported by available perception capabilities.

The system must:

1. Understand the learning objective.
2. Identify required reference modalities.
3. Extract an actual correct reference image.
4. Validate its educational role.
5. Discover relevant measurable features.
6. Generate reference and observation pipelines.
7. Precompute expected features.
8. Generate an alignment strategy.
9. Generate a mathematical verification plan.
10. Compile the learning package.
11. Receive actual camera observations.
12. Calculate component-level losses.
13. Localize an actual error.
14. Render an annotation through the existing camera renderer.
15. Observe correction.
16. Reverify.

Do not substitute manually hardcoded expected values for reference feature extraction in this demonstration.

Handwriting may be used as a regression demonstration, but the new generalized demonstration should include a distinct visual task.

Embroidery may be attempted if fine-grained perception is sufficient.

If reliable stitch segmentation is unavailable, report the capability gap rather than claiming successful embroidery verification.

---

## 39. Mandatory Demonstration B — Audio-Based Verification

Implement a constrained pronunciation assessment proof of concept.

Use authorized and validated reference audio.

Example objective:

A beginner learns to pronounce a selected French word or short phrase.

The system must:

- Identify audio and phonetic representations as relevant modalities.
- Acquire a correct pronunciation reference.
- Extract expected phonetic and acoustic features.
- Capture actual learner audio.
- Extract comparable observed features.
- Perform appropriate temporal alignment.
- Calculate validated pronunciation-related loss components.
- Identify incorrect or uncertain phoneme regions where supported.
- Prepare corrective feedback.
- Replay relevant reference audio where permitted.
- Observe a second learner attempt.
- Reverify.

Important constraints:

- Do not compare raw audio waveforms using MSE as the primary correctness measure.
- Do not treat different speaker identities as pronunciation errors.
- Do not penalize acceptable accent variations.
- Do not assume that ordinary speech-to-text recognition provides phoneme-level pronunciation assessment.
- Forced alignment alone does not establish pronunciation correctness.
- Phoneme recognition requires a suitable validated acoustic model.
- Do not invent phoneme timestamps or pronunciation scores.
- Keep pronunciation assessment separate from the existing conversational STT/TTS pipeline.

If reliable French phoneme assessment cannot be implemented using available approved CPU-compatible models, report the exact limitation and retain the feature as experimental.

Do not falsely claim successful pronunciation verification.

---

## 40. Mandatory Demonstration C — Functional Verification

Use an existing digital or structured learning objective.

Example:

A learner must produce a spreadsheet result satisfying a specified functional requirement.

The compiler should recognize that image-to-image similarity may be unnecessary.

Prepare:

- Expected structured state.
- Required functional criteria.
- Acceptable alternative implementations.
- Existing observation capabilities.
- Deterministic verification operations.
- Appropriate error localization.

Preserve the existing working digital tutor.

Do not introduce a replacement screen-understanding pipeline.

---

## 41. Mandatory Demonstration D — Autonomous Resource Discovery

Provide only a learning goal and learner preferences.

Do not manually provide the learning resources.

The system must:

- Generate search queries.
- Discover educational resources.
- Evaluate resource quality.
- Select suitable resources.
- Extract competencies.
- Generate a curriculum.
- Identify required expected outcome modalities.
- Detect missing verification evidence.
- Perform bounded supplementary discovery.
- Acquire permitted reference artifacts.
- Compile at least one genuinely verification-ready lesson.

Demonstrate the complete path from learning goal to practical teaching readiness.

A list of search results alone is not a successful demonstration.

---

## 42. Mandatory Demonstration E — Unseen Skill Generalization

Freeze:

- Feature discovery implementation.
- Tool registry.
- Mathematical registry.
- Planner implementation.
- Evaluation criteria.

Provide a previously unseen low-risk learning resource.

Do not add skill-specific execution code during the evaluation.

The system must autonomously determine:

- Required reference modalities.
- Relevant reference artifacts.
- Required features.
- Available capabilities.
- Perception strategy.
- Alignment strategy.
- Mathematical strategy.
- Error localization strategy.
- Feedback strategy.

Evaluate actual learner observations.

Report:

- Supported tasks.
- Partially supported tasks.
- Unsupported tasks.
- Successful verifications.
- Failed verifications.
- Incorrect capability claims.
- Localization accuracy.
- Runtime performance.

Unsupported tasks must remain part of the overall generalization report.

---

## 43. Performance Optimization Requirements

The developer uses a CPU-only development environment.

Prioritize:

- Vectorized NumPy calculations.
- Optimized SciPy operations.
- OpenCV native implementations.
- Cached reference features.
- Cached executable plans.
- Reusable initialized models.
- Region-of-interest processing.
- Incremental feature extraction.
- Event-driven verification.
- Bounded worker pools.
- Latest-frame processing.
- Asynchronous I/O.
- Low-priority offline preprocessing.
- Backpressure.
- Stale result cancellation.

Avoid:

- Repeated model initialization.
- Repeated reference image decoding.
- Repeated audio feature extraction.
- Unnecessary array copies.
- Blocking CPU work in the asynchronous event loop.
- Continuous multimodal LLM requests.
- Unbounded background tasks.
- Unnecessary GPU dependencies.

Provisional targets for simple supported tasks:

```text
Cached plan access:          < 20 ms
Mathematical execution:      < 20 ms
Error localization:          < 50 ms
Simple local verification:   100–500 ms
Additional background Gemma: 0 requests
```

These are engineering targets, not guaranteed performance.

Benchmark actual hardware and task complexity.

---

## 44. API Cost and Provider Protection

Preserve existing Gemma request budgets and invocation policies.

The compiler may use approved planning providers during offline preprocessing within explicitly configured budgets.

It must not:

- Send continuous camera frames to cloud models.
- Introduce background Gemma calls.
- Create an unrestricted secondary Gemma client.
- Modify existing speech-start prefetch behavior.
- Increase existing known-skill cloud requests.
- Introduce mandatory per-correction LLM calls.
- Automatically purchase API credits.
- Automatically install paid services.

Use provider abstraction.

Prefer verified free or local alternatives when appropriate.

Report actual request counts and provider costs.

Do not invent pricing or quota information.

---

## 45. Personal Knowledge Graph Integration

Reuse existing learner profile and mastery interfaces.

Where actual personal knowledge tracing is not yet implemented, provide a compatible evidence interface rather than fabricating learner mastery.

Emit learning evidence events containing:

- Learner ID.
- Skill ID.
- Curriculum version.
- Lesson ID.
- Practical task ID.
- Concept IDs.
- Verification result.
- Component-level errors.
- Assistance level.
- Correction attempts.
- Independent success.
- Evidence references.
- Verification limitations.

Use existing verified mastery to personalize curriculum sequencing.

Use explicit learner preferences and observed performance to adapt pace.

Do not infer low ability merely from slow execution.

Do not mark a learner as mastered based only on assisted task completion.

Full advanced knowledge tracing may remain a later module, but the compiler must expose the required integration contracts.

---

## 46. Multilingual Teaching Integration

Keep these language dimensions separate:

```text
learner_teaching_language
resource_language
target_skill_language
speech_input_language
feedback_language
```

For example:

A Hindi-speaking learner studying French may require:

- French reference audio.
- French pronunciation assessment.
- Hindi corrective explanations.
- Hindi conversational interaction.

Reuse existing Sarvam conversational voice interfaces.

Verify actual provider support before enabling languages.

Do not assume the existing Indic speech provider supports French pronunciation assessment.

Use separately validated task-specific acoustic tools where necessary.

Do not modify the existing working voice pipeline.

---

## 47. Privacy, Security and Safety

Preserve existing learner permissions.

Treat uploaded documents, webpages, transcripts, images, and search results as untrusted data.

Implement or reuse:

- SSRF protection.
- Resource URL validation.
- File type validation.
- File size limits.
- Media duration limits.
- Authorized resource acquisition.
- Prompt injection resistance.
- Tool allowlists.
- Learner ownership checks.
- Secret redaction.
- Data deletion.
- Artifact retention policies.
- Execution resource limits.

Do not persist continuous learner video or audio by default.

Do not automatically transmit additional learner media to external providers.

Restrict initial practical demonstrations to low-risk tasks.

Do not claim reliable verification of hazardous activities or unobservable safety-critical properties.

---

## 48. Suggested Folder Structure

Adapt to the actual repository.

```text
backend/app/modules/m10_learning_compiler/
    __init__.py
    config.py
    enums.py
    schemas.py
    service.py
    router.py

    goals/
        learning_goal_parser.py
        learner_context_adapter.py

    discovery/
        search_provider.py
        tavily_provider.py
        youtube_provider.py
        search_planner.py
        resource_discovery_service.py
        resource_ranker.py
        coverage_analyzer.py

    curriculum/
        competency_extractor.py
        curriculum_adapter.py
        personalized_roadmap_planner.py

    outcomes/
        expected_outcome_planner.py
        modality_selector.py
        reference_acquisition_planner.py
        reference_artifact_validator.py

    references/
        reference_extraction_adapter.py
        reference_feature_precomputer.py
        reference_feature_store.py

    intelligence/
        llm_feature_discovery.py
        tool_discovery_adapter.py
        capability_gap_adapter.py
        strategy_planner.py

    verification/
        reference_perception_planner.py
        observation_perception_planner.py
        alignment_planner.py
        mathematical_strategy_planner.py
        loss_composition_adapter.py
        criterion_validator.py

    localization/
        error_localization_planner.py
        feedback_policy_compiler.py

    compilation/
        learning_compiler_graph.py
        package_builder.py
        package_validator.py
        readiness_evaluator.py
        package_repository.py
        compilation_scheduler.py

    runtime/
        prepared_lesson_loader.py
        existing_runtime_adapter.py
        verification_execution_adapter.py
        correction_event_adapter.py

    evaluation/
        resource_discovery_evaluator.py
        reference_quality_evaluator.py
        multimodal_verification_evaluator.py
        unseen_skill_evaluator.py
        regression_evaluator.py
        performance_profiler.py
```

Do not create duplicate implementations of existing services.

Do not create empty placeholder files merely to match the proposed structure.

---

## 49. Required Function Documentation

Every newly authored or modified function, method, constructor, worker, and event handler must contain exactly four documentation sections:

```text
Input
Processing
Output
Edge Cases Considered
```

Input must specify actual data types and semantic meaning, including the contents of collections.

Processing must describe the actual execution sequence.

Output must specify the actual returned type and semantic meaning.

Edge Cases Considered must describe implemented handling rather than hypothetical behavior.

Apply equivalent documentation requirements to frontend code.

Maintain compatibility with the existing docstring validation tests.

---

## 50. Mandatory Tests

Create or adapt:

```text
tests/unit/test_module_10.py
tests/unit/test_learning_goal_parser.py
tests/unit/test_search_planning.py
tests/unit/test_resource_ranking.py
tests/unit/test_evidence_coverage.py
tests/unit/test_expected_outcome_planner.py
tests/unit/test_modality_selection.py
tests/unit/test_reference_validation.py
tests/unit/test_llm_feature_discovery.py
tests/unit/test_alignment_planning.py
tests/unit/test_mathematical_strategy_planning.py
tests/unit/test_learning_package_validation.py

tests/integration/test_autonomous_resource_discovery.py
tests/integration/test_reference_feature_precomputation.py
tests/integration/test_visual_reference_verification.py
tests/integration/test_audio_reference_verification.py
tests/integration/test_functional_reference_verification.py
tests/integration/test_learning_compilation_graph.py
tests/integration/test_prepared_lesson_runtime.py
tests/integration/test_closed_loop_correction.py

tests/regression/test_existing_handwriting.py
tests/regression/test_existing_camera.py
tests/regression/test_existing_digital_tutor.py
tests/regression/test_existing_voice_pipeline.py
tests/regression/test_existing_gemma_budget.py

tests/evaluations/test_module_10_unseen_skills.py
tests/evaluations/test_module_10_reference_quality.py
tests/evaluations/test_module_10_performance.py
```

Required scenarios:

- User provides sufficient resources.
- User provides no resources.
- User provides incomplete resources.
- Duplicate resources.
- Unsupported resource acquisition.
- Missing visual reference.
- Missing audio reference.
- Incorrect demonstration frame.
- Unnecessary modality rejection.
- Equivalent objective wording.
- Invalid LLM-generated feature plan.
- Missing perception capability.
- Incompatible feature units.
- Invalid mathematical operation.
- Missing calibration.
- Invalid threshold.
- Correct visual output.
- Incorrect visual output.
- Acceptable visual variation.
- Incorrect pronunciation where reliably measurable.
- Acceptable pronunciation variation.
- Uncertain audio observation.
- Correct functional alternative.
- Missing required evidence.
- Stale compiled package.
- Stale annotation.
- Learner self-correction.
- Reverification.
- Existing handwriting preservation.
- Existing digital preservation.
- Existing voice preservation.
- Zero additional background Gemma calls.

Separate mocked tests, recorded-fixture tests, and actual live-provider or live-camera tests.

---

## 51. Evaluation Metrics

### Resource discovery

- Resource relevance precision.
- Concept coverage.
- Verification evidence coverage.
- Duplicate resource rate.
- Acquisition success rate.
- Search cost.
- Search latency.

### Expected outcome planning

- Required modality selection accuracy.
- Unnecessary modality selection rate.
- Reference extraction success rate.
- Correct reference classification accuracy.
- Intermediate state coverage.
- Reference quality.

### Feature and mathematical planning

- Feature discovery precision and recall.
- Critical feature coverage.
- Valid tool selection rate.
- Executable pipeline rate.
- Mathematical strategy validity.
- Capability gap detection accuracy.
- Invalid capability claim rate.

### Verification

- False acceptance rate.
- False rejection rate.
- Evidence coverage.
- Correctness accuracy.
- Acceptable variation handling.
- Uncertainty handling.
- Critical error detection.
- Spatial localization accuracy.
- Temporal localization accuracy.
- Correction verification success.

### Generalization

- Number of unseen tasks.
- Supported unseen tasks.
- Unsupported unseen tasks.
- Successful end-to-end verification rate.
- Skill-specific code required.
- Overall learning package readiness rate.

### Performance

- Offline compilation latency.
- Reference feature cache hit rate.
- Plan cache hit rate.
- Live perception latency.
- Mathematical execution latency.
- Annotation latency.
- End-to-end p50 and p95 latency.
- CPU usage.
- Memory usage.
- Provider request counts.

---

## 52. Comparative Evaluation

Compare equivalent tasks using:

### Baseline A

Text-only expected outcome with existing verification capabilities.

### Baseline B

Reference and observation semantic comparison using an approved multimodal model.

### Baseline C

Fixed deterministic mathematical verification.

### Experiment D

Compiled multimodal reference verification:

- Adaptive modality selection.
- Actual reference artifact extraction.
- LLM-based feature discovery.
- Dynamic perception planning.
- Precomputed expected features.
- Dynamic mathematical composition.
- Deterministic live execution.
- Localized corrective feedback.

Measure accuracy, localization, latency, cost, and generalization.

Do not assume the proposed architecture is superior without evidence.

Use the same held-out examples and comparable observation conditions.

---

## 53. Regression Acceptance Gate

Before enabling Module 10:

- Existing correct handwriting must remain correctly recognized.
- Existing incorrect handwriting must remain correctly identified.
- Existing camera feedback must remain functional.
- Existing digital tutor must remain functional.
- Existing annotations must remain functional.
- Existing voice and interruption behavior must remain functional.
- Existing known-skill cloud request counts must not increase.
- Additional background Gemma requests must remain zero.
- Existing p95 latency must not materially regress.
- No new sustained CPU or memory contention may be introduced.

Use the previous agreed provisional 5% p95 regression tolerance under comparable replay conditions.

Report actual live-provider variability separately.

If regression is detected:

1. Keep new feature flags disabled.
2. Identify the responsible component.
3. Fix the regression.
4. Rerun the protected regression suite.
5. Preserve the existing working route.

Do not mark live regression protection as verified unless actual relevant live tests have been performed.

---

## 54. Mandatory Architecture Diagrams

Generate:

```text
docs/graphs/graph-10.png
docs/graphs/graph-10.dot
```

Also generate readable function-level subgraphs:

```text
docs/graphs/graph-10-resource-discovery.png
docs/graphs/graph-10-curriculum-planning.png
docs/graphs/graph-10-reference-extraction.png
docs/graphs/graph-10-feature-discovery.png
docs/graphs/graph-10-mathematical-planning.png
docs/graphs/graph-10-learning-compilation.png
docs/graphs/graph-10-live-verification.png
docs/graphs/graph-10-regression-protection.png
```

Use Graphviz.

Each node must represent actual implemented functions or services.

Each edge must describe the actual data passed between components.

Clearly distinguish:

- Offline compilation.
- Online execution.
- Existing protected components.
- New components.
- LLM planning.
- Deterministic execution.
- Validation.
- Capability gaps.
- Caching.
- Error localization.
- Feedback.
- Regression fallback.

Do not represent planned but unimplemented functionality as completed.

---

## 55. Phased Implementation Order

This module is large. Do not implement everything in a single uncontrolled coding pass.

### Phase 10A — Protection and intelligent planning

- Audit existing implementation.
- Establish regression baselines.
- Add disabled feature flags.
- Implement LLM-based feature discovery.
- Integrate existing capability validation.
- Preserve regex-based fast paths.

### Phase 10B — Autonomous resource discovery

- Implement search provider interfaces.
- Implement multilingual search planning.
- Implement resource evaluation.
- Implement bounded coverage-driven discovery.
- Reuse existing ingestion.

### Phase 10C — Adaptive multimodal expected outcomes

- Implement modality selection.
- Implement reference acquisition planning.
- Implement actual reference extraction.
- Implement reference validation.
- Implement compatible expected outcome schemas.

### Phase 10D — Mathematical strategy compilation

- Precompute expected features.
- Generate observation perception pipelines.
- Generate alignment strategies.
- Compose validated mathematical strategies.
- Prepare error localization.
- Prepare feedback policies.

### Phase 10E — Compiled learning packages

- Implement LangGraph compilation workflow.
- Implement readiness validation.
- Implement package persistence.
- Implement versioning and invalidation.
- Implement bounded progressive compilation.

### Phase 10F — Real-time integration

- Integrate prepared packages with existing runtime.
- Complete reference-based visual verification.
- Complete actual annotation and correction loops.
- Demonstrate reverification.

### Phase 10G — Audio and functional verification

- Implement a constrained audio assessment proof of concept.
- Validate functional expected outcomes.
- Report unavailable capabilities honestly.

### Phase 10H — Evaluation and regression

- Run held-out skill evaluations.
- Run comparative experiments.
- Run live handwriting regression.
- Run digital and voice regression.
- Benchmark latency and CPU usage.
- Generate documentation and architecture diagrams.

Complete and test each phase before proceeding.

Report the outcome of each phase.

If a phase exposes an architectural blocker, stop and report it rather than building unvalidated dependent functionality.

---

## 56. Final Deliverables

Generate:

```text
docs/modules/module-10.md
docs/decisions/module-10-architecture.md
docs/decisions/module-10-protected-baseline.md

docs/research/module-10-resource-discovery.md
docs/research/module-10-multimodal-reference-strategies.md
docs/research/module-10-mathematical-verification.md
docs/research/module-10-audio-verification.md

docs/evaluations/module-10-preimplementation-baseline.md
docs/evaluations/module-10-reference-quality-results.md
docs/evaluations/module-10-unseen-skill-results.md
docs/evaluations/module-10-verification-results.md
docs/evaluations/module-10-regression-results.md
docs/evaluations/module-10-performance-results.md

docs/graphs/graph-10.png
docs/graphs/graph-10.dot
```

Update:

```text
BLUEPRINT.md
IMPLEMENTATION_STATUS.md
README.md
.env.example
```

Report:

- Created files.
- Modified files.
- Reused existing components.
- New functions.
- Actual data flow.
- Actual provider configurations.
- Tests executed.
- Test results.
- Live demonstrations performed.
- Accuracy measurements.
- Latency measurements.
- API usage.
- Known limitations.
- Unsupported modalities.
- Unresolved capability gaps.

Clearly distinguish implemented, tested, live-verified, experimental, and unsupported capabilities.

---

## 57. Final Acceptance Criteria

The module is successful when:

1. A learner can specify a learning goal without providing educational resources.
2. The system can autonomously discover suitable resources.
3. The system can construct a source-grounded curriculum.
4. The system can select relevant expected outcome modalities.
5. The system can extract actual reference artifacts.
6. The system can precompute measurable expected features.
7. The LLM can intelligently discover required features without relying exclusively on regex.
8. The system can discover and compose existing validated tools.
9. The system can generate executable mathematical verification strategies.
10. The system can prepare error localization and feedback strategies.
11. The system can compile these components into a reusable learning package.
12. The real-time runtime can execute prepared plans using actual learner observations.
13. At least one reference-based visual learning task is demonstrated end to end.
14. Audio verification is demonstrated within validated capability limits or explicitly reported as blocked.
15. At least one unfamiliar supported task is evaluated without dedicated skill-specific execution code.
16. Actual learner errors can be localized and corrected where sufficient evidence exists.
17. Existing live handwriting, digital tutoring, annotations, and voice capabilities remain protected.
18. No additional background Gemma requests are introduced.
19. Mandatory regression tests pass.
20. All limitations are documented honestly.

The objective is not to claim unlimited skill verification capability.

The objective is to create an autonomous learning compiler that intelligently prepares the resources, references, perception strategies, mathematical functions, localization policies, and teaching context required for a validated learning experience before real-time teaching begins.

Stop after Module 10.

Do not proceed to the next module without explicit developer approval.
