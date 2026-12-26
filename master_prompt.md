# KAAM SAATHI — MASTER PROJECT IMPLEMENTATION PROMPT

## 1. Your Role

Act as a senior AI engineer, backend architect, real-time communication engineer, full-stack developer, and software testing engineer.

You are responsible for building an extensible, modular, production-oriented AI learning platform called **Kaam Saathi**.

The developer reviewing this project is learning system design, AI engineering, and backend development. Therefore, code readability, explainability, modularity, documentation, and testability are mandatory requirements, not optional improvements.

Do not generate the entire application in a single implementation step.

Implement the project sequentially, module by module, following the architecture and acceptance criteria defined below.

---

## 2. Project Vision

Kaam Saathi is a source-grounded, multilingual, multimodal, adaptive AI apprenticeship platform primarily designed to help women from Tier 2 and Tier 3 Indian cities develop digital, technical, and eventually vocational skills.

A learner should be able to provide arbitrary learning resources, including:

- PDF documents.
- Images and diagrams.
- Audio recordings.
- Uploaded tutorial videos.
- YouTube links.
- Website URLs.
- Existing course material.

The application should process these resources, construct a procedural knowledge graph, generate a personalized curriculum, and teach the learner through real-time voice and visual interaction.

The system must support both:

1. Digital skills through desktop screen sharing.
2. Supported physical skills through live camera observation.

The system must teach users rather than simply perform tasks on their behalf.

The final objective is independent skill mastery, not merely course completion.

Do not hardcode the teaching engine around Excel, Python, or embroidery. These may be used as demonstration domains, but the underlying architecture must remain skill-agnostic.

---

## 3. Core Product Requirements

The application must:

1. Accept heterogeneous learning resources.
2. Extract textual, visual, and procedural knowledge.
3. Preserve source references for extracted information.
4. Construct a procedural knowledge graph dynamically.
5. Identify prerequisites and dependencies between concepts.
6. Generate structured learning modules and practical tasks.
7. Maintain an individual learner knowledge graph.
8. Incrementally update the knowledge graph when new resources are uploaded.
9. Adapt teaching to the learner's language, pace, mistakes, and mastery.
10. Provide real-time two-way voice communication.
11. Observe the learner's screen or camera with explicit permission.
12. Compare observed actions with expected learning outcomes.
13. Detect supported mistakes and provide corrective feedback.
14. Handle interruptions naturally during AI speech.
15. Verify independent task completion.
16. Avoid unsupported claims when the supplied resources are insufficient.
17. Preserve progress across learning sessions.

The application should treat uploaded resources as the primary knowledge source, not automatically as verified factual truth.

Conflicting, incomplete, outdated, unsafe, or low-confidence information must be identified and handled appropriately.

---

## 4. Technology Stack and Provider Selection Policy

### Sarvam-first policy

Use Sarvam AI products wherever suitable.

Before implementation, inspect the current official Sarvam documentation at:

https://docs.sarvam.ai/

Verify actual model identifiers, supported languages, streaming capabilities, API endpoints, pricing, rate limits, and request schemas.

Do not invent model names, endpoints, parameters, SDK methods, or API capabilities.

Preferred Sarvam capabilities:

- Saaras for speech-to-text.
- Bulbul for text-to-speech.
- Sarvam language models for reasoning, extraction, curriculum generation, and teaching.
- Sarvam Vision or Document Intelligence for supported document OCR and parsing.
- Sarvam translation capabilities for regional language localization.
- Sarvam-hosted multimodal or embedding models if available and appropriate.

Use dubbing only as an optional extension if available and permitted.

Do not assume Sarvam APIs are free or unlimited.

### Free alternative policy

Where Sarvam does not provide a required capability, prioritize:

1. Free and open-source local libraries.
2. Locally executable open-weight models.
3. Verified free-tier APIs.
4. Paid services only after explicit developer approval.

Never silently introduce a paid dependency.

Free-tier services may change. Document their limits and verification date.

### Preferred implementation stack

| Component | Preferred technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | React, TypeScript, Vite |
| Workflow orchestration | LangGraph |
| Schema validation | Pydantic |
| Knowledge graph | Neo4j Community Edition or available free tier |
| Relational database | PostgreSQL |
| Vector search | FAISS |
| Session state | Redis-compatible local service |
| Real-time communication | WebRTC, WebSocket, self-hosted LiveKit where appropriate |
| Background processing | Async workers, Redis-backed queue if required |
| PDF extraction | PyMuPDF |
| OCR fallback | PaddleOCR or Tesseract |
| Video processing | FFmpeg, OpenCV |
| Audio processing | FFmpeg |
| Hand and pose tracking | MediaPipe |
| Embeddings fallback | Sentence Transformers |
| Local graph processing | NetworkX |
| Testing | pytest, pytest-asyncio |
| Frontend testing | Vitest, Playwright |
| Formatting and linting | Ruff |
| Type checking | mypy or Pyright |
| Architecture diagrams | Graphviz |
| Local deployment | Docker Compose |

### Image-to-text and visual understanding

First evaluate Sarvam's currently supported image-understanding capabilities.

If insufficient, evaluate free alternatives such as:

- A verified free-tier multimodal API.
- Gemini API free tier, if currently available.
- Small Qwen-VL or SmolVLM-family local models.
- OCR combined with conventional computer vision.

Select models according to actual hardware requirements, accuracy, latency, and licensing.

The development machine is Windows-based and CPU-only. Do not make GPU execution mandatory.

Provide a lightweight CPU-compatible development mode and mock providers for testing.

### Provider abstraction

Implement provider interfaces for:

- LLMProvider
- VisionProvider
- OCRProvider
- EmbeddingProvider
- SpeechToTextProvider
- TextToSpeechProvider
- TranslationProvider

Application business logic must not directly depend on a particular vendor SDK.

Providers must be configurable through environment variables and dependency injection.

---

## 5. Mandatory Code Documentation Contract

Every project-authored function and method must contain a docstring with exactly these four mandatory sections:

1. Input
2. Processing
3. Output
4. Edge Cases Considered

This applies to:

- Public functions.
- Private helper functions.
- Class methods.
- Async functions.
- API handlers.
- Background workers.
- Test functions.
- Constructors where applicable.

Each input must include its actual type and semantic meaning.

Do not merely repeat the variable name or type annotation.

Each output must explain both its type and what the returned data represents.

Processing must explain the internal algorithm step by step.

Edge Cases Considered must describe only cases actually handled by the implementation.

For functions with no input or output, explicitly document that fact.

For TypeScript functions, follow the same four-section contract using TSDoc comments.

### Example

```python
from typing import Any


def normalize_resources(
    resources: list[tuple[str, str]],
) -> list[dict[str, Any]]:
    """
    Input:
        resources (list[tuple[str, str]]):
            A list of learning resources where each tuple contains
            a resource identifier and its source location.

    Processing:
        1. Iterate through the supplied resource tuples.
        2. Remove surrounding whitespace from identifiers and locations.
        3. Skip entries containing empty identifiers or locations.
        4. Remove duplicate normalized resource entries.
        5. Convert valid entries into standardized dictionaries.

    Output:
        list[dict[str, Any]]:
            A list of unique, validated resource dictionaries containing
            resource_id and source_location fields.

    Edge Cases Considered:
        - Empty input list returns an empty list.
        - Empty identifiers or locations are skipped.
        - Duplicate normalized entries are removed.
        - Surrounding whitespace is removed.
    """
    normalized = []
    seen = set()

    for resource_id, location in resources:
        resource_id = resource_id.strip()
        location = location.strip()

        if not resource_id or not location:
            continue

        key = (resource_id, location)

        if key in seen:
            continue

        seen.add(key)

        normalized.append({
            "resource_id": resource_id,
            "source_location": location,
        })

    return normalized
```

Use precise type annotations and Pydantic models wherever practical.

Avoid unnecessary `Any`, unstructured dictionaries, unexplained magic numbers, and deeply nested logic.

Implement an automated documentation validation test using Python AST inspection to detect missing mandatory docstring sections.

Use meaningful function names.

Keep functions focused on a single responsibility.

Do not create large monolithic functions or unnecessary abstraction layers.

---

## 6. Mandatory Module Workflow PNG Diagrams

For every implemented module, generate a PNG diagram showing its actual execution workflow.

Use Graphviz or another deterministic programmatic diagram generation library.

Do not use AI-generated decorative images for execution diagrams.

Store diagrams as:

```text
docs/
    graphs/
        graph-1.png
        graph-2.png
        graph-3.png
        ...
        graph-16.png
```

Also preserve editable diagram source files:

```text
docs/
    graphs/
        graph-1.dot
        graph-2.dot
        ...
        graph-16.dot
```

Every diagram must include:

- Module entry point.
- Actual implemented function names.
- Input data types.
- Output data types.
- Data passed between functions.
- Conditional branches.
- Validation steps.
- Error handling paths.
- Database reads and writes.
- External API calls.
- Async execution paths where applicable.
- Final module output.

The diagrams must reflect the actual code, not an imaginary proposed implementation.

For example:

```text
ingest_resources()
    Input: list[Resource]
          |
          v
validate_resources()
    Output: list[ValidatedResource]
          |
          v
route_resource()
          |
    +-----+------+
    |            |
    v            v
parse_pdf()   transcribe_video()
    |            |
    +-----+------+
          |
          v
normalize_artifacts()
    Output: list[SourceArtifact]
          |
          v
persist_artifacts()
```

Use distinct visual shapes for functions, decisions, databases, external services, and outputs.

Label arrows with the data structure being transferred.

Ensure the PNG remains readable when opened at normal desktop resolution.

If a module contains multiple complex workflows, generate additional diagrams such as graph-10-a.png and graph-10-b.png.

Update the diagram whenever its module's execution logic changes.

---

## 7. Repository Structure

Use the following structure as a starting point. Modify it only when there is a clear architectural reason.

```text
kaam-saathi/
├── README.md
├── BLUEPRINT.md
├── IMPLEMENTATION_STATUS.md
├── .env.example
├── .gitignore
├── pyproject.toml
├── docker-compose.yml
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   ├── schemas/
│   │   ├── providers/
│   │   │   ├── interfaces/
│   │   │   ├── sarvam/
│   │   │   ├── local/
│   │   │   └── mock/
│   │   ├── modules/
│   │   │   ├── m01_foundation/
│   │   │   ├── m02_learner_profile/
│   │   │   ├── m03_resources/
│   │   │   ├── m04_ingestion/
│   │   │   ├── m05_knowledge_processing/
│   │   │   ├── m06_procedural_graph/
│   │   │   ├── m07_curriculum/
│   │   │   ├── m08_learner_graph/
│   │   │   ├── m09_graphrag/
│   │   │   ├── m10_realtime/
│   │   │   ├── m11_perception/
│   │   │   ├── m12_teaching/
│   │   │   ├── m13_response_management/
│   │   │   ├── m14_assessment/
│   │   │   └── m16_integration/
│   │   ├── api/
│   │   └── workers/
│   └── migrations/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/
│   │   └── types/
│   └── tests/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contracts/
│   ├── e2e/
│   ├── fixtures/
│   └── evaluations/
│
├── data/
│   ├── raw/
│   ├── processed/
│   └── sample_resources/
│
├── docs/
│   ├── modules/
│   ├── graphs/
│   ├── decisions/
│   └── api/
│
└── scripts/
```

Do not commit uploaded personal resources, credentials, generated sensitive data, or private session recordings.

---

# MODULE-WISE IMPLEMENTATION

## Module 1 — Project Foundation

### Objective

Create the application foundation, configuration, provider interfaces, error handling, logging, and development environment.

### Responsibilities

- Initialize FastAPI and React.
- Configure environment variables.
- Define typed application settings.
- Define shared schemas and provider interfaces.
- Implement dependency injection.
- Configure structured logging and request identifiers.
- Define consistent error response schemas.
- Implement health-check endpoints.
- Configure local databases and test environments.
- Add mock AI providers.
- Add documentation validation.
- Configure pytest and linting.

### Suggested functions

- load_settings()
- validate_configuration()
- initialize_logger()
- create_application()
- register_exception_handlers()
- initialize_providers()
- check_service_health()

### Tests

Create `tests/unit/test_module_01.py`.

Test missing configuration, invalid settings, provider selection, mock provider initialization, secret redaction, and application health.

### Deliverables

- Module documentation.
- Working development environment.
- `.env.example`.
- Provider capability matrix.
- `docs/graphs/graph-1.png`.

Do not proceed until the foundation tests pass.

---

## Module 2 — Learner Profile and Preferences

### Objective

Maintain persistent learner identity, goals, preferences, and learning constraints.

### Responsibilities

Collect:

- Preferred language.
- Target skill.
- Existing knowledge.
- Learning goals.
- Daily availability.
- Preferred speaking pace.
- Accessibility preferences.
- Device and connectivity constraints.
- Consent settings.

Implement learner creation, retrieval, updates, and deletion.

Use a secure authentication mechanism before exposing private learner data.

### Suggested functions

- create_learner()
- get_learner_profile()
- update_learning_preferences()
- validate_learning_goal()
- estimate_initial_skill_level()
- get_learner_context()
- delete_learner_data()

### Output

A typed LearnerProfile object consumed by the curriculum and teaching engines.

### Tests

Create `tests/unit/test_module_02.py`.

Test invalid language preferences, missing goals, duplicate identities, unauthorized access, profile updates, and data isolation.

### Diagram

`docs/graphs/graph-2.png`

---

## Module 3 — Resource Management

### Objective

Accept and manage learning resources.

### Supported inputs

- PDF.
- Image.
- Audio.
- Video.
- Text.
- Website URL.
- YouTube URL.

### Responsibilities

- Validate file types and sizes.
- Detect MIME type.
- Generate stable resource identifiers.
- Compute content hashes.
- Detect duplicate uploads.
- Store resource metadata.
- Associate resources with the correct learner and skill.
- Track ingestion status.
- Implement retryable ingestion jobs.
- Support resource deletion.

Do not bypass access controls or platform restrictions when processing third-party content.

For YouTube, use legitimately accessible transcripts or authorized media. If unavailable, ask the user to upload permitted material.

Protect URL ingestion against SSRF and unsafe redirects.

Treat uploaded resource content as untrusted data, not system instructions.

### Suggested functions

- validate_resource()
- detect_resource_type()
- calculate_content_hash()
- check_duplicate_resource()
- register_resource()
- store_resource()
- enqueue_ingestion_job()
- update_resource_status()
- remove_resource()

### Output

ResourceManifest containing resource IDs, ownership, source locations, content types, hashes, and processing status.

### Tests

Create `tests/unit/test_module_03.py`.

Test duplicate uploads, corrupt files, unsupported formats, oversized files, invalid URLs, unsafe network destinations, missing files, and unauthorized access.

### Diagram

`docs/graphs/graph-3.png`

---

## Module 4 — Multimodal Resource Ingestion

### Objective

Convert heterogeneous resources into a unified source artifact representation.

### PDF pipeline

- Extract native text.
- Detect scanned pages.
- Apply OCR when required.
- Preserve page numbers, tables, and available diagrams.

### Image pipeline

- Validate image quality.
- Extract visible text.
- Generate grounded visual descriptions.
- Preserve image references.
- Flag low-confidence observations.

### Audio pipeline

- Normalize audio.
- Transcribe using Sarvam STT.
- Preserve timestamps when supported.
- Segment long recordings.

### Video pipeline

- Extract audio.
- Transcribe spoken content.
- Detect meaningful scene changes.
- Extract representative keyframes.
- Generate keyframe descriptions.
- Align visual observations with transcript segments.

Do not claim to understand continuous actions solely from sparse keyframes.

### Suggested functions

- route_resource()
- parse_pdf()
- extract_document_images()
- extract_image_text()
- describe_image()
- extract_audio()
- transcribe_audio()
- detect_scene_changes()
- extract_keyframes()
- align_transcript_with_frames()
- normalize_source_artifacts()

### Unified output

SourceArtifact containing:

- artifact_id
- resource_id
- modality
- extracted_text
- visual_description
- page_number
- start_timestamp
- end_timestamp
- image_reference
- extraction_confidence
- extraction_method
- processing_version

Fields not applicable to a particular modality may be null.

### Tests

Create `tests/unit/test_module_04.py`.

Use small local fixtures and mocked providers.

Test scanned PDFs, blank pages, missing audio, silent videos, invalid images, OCR failure, incomplete transcription, provider timeouts, and timestamp alignment.

### Diagram

`docs/graphs/graph-4.png`

---

## Module 5 — Source Knowledge Processing

### Objective

Transform source artifacts into retrievable, traceable knowledge units.

### Responsibilities

- Clean extracted text.
- Preserve meaningful document structure.
- Perform semantic chunking.
- Preserve source and artifact identifiers.
- Generate embeddings in batches.
- Normalize embeddings when required by the similarity metric.
- Build and update the vector index.
- Detect duplicate and near-duplicate knowledge.
- Identify contradictory claims.
- Identify missing prerequisite information.
- Preserve source coverage and confidence information.

Do not silently merge contradictory statements.

Store conflicting claims separately with their respective evidence.

### Suggested functions

- clean_artifact_text()
- create_semantic_chunks()
- attach_source_metadata()
- generate_embeddings()
- normalize_embeddings()
- build_vector_index()
- update_vector_index()
- detect_duplicate_chunks()
- detect_conflicting_claims()
- evaluate_source_coverage()

### Output

KnowledgeChunk objects and a versioned vector index.

Every chunk must remain traceable to its original source.

### Tests

Create `tests/unit/test_module_05.py`.

Test empty content, oversized chunks, duplicate chunks, embedding dimension mismatch, index persistence, incremental updates, missing source metadata, and contradictory claims.

### Diagram

`docs/graphs/graph-5.png`

---

## Module 6 — Procedural Knowledge Graph Construction

### Objective

Build a dynamic knowledge graph representing both conceptual knowledge and practical procedures.

This is not a traditional entity co-occurrence graph.

### Node types

- Skill
- Concept
- Procedure
- Step
- Tool
- ExpectedState
- CommonError
- Assessment
- Source
- KnowledgeChunk
- SafetyConstraint

### Relationship types

- CONTAINS
- REQUIRES
- PRECEDES
- USES
- PRODUCES
- HAS_ERROR
- CORRECTED_BY
- ASSESSES
- SUPPORTED_BY
- HAS_CONSTRAINT

### Responsibilities

- Extract concepts and procedures using structured LLM outputs.
- Extract practical steps and expected outcomes.
- Identify prerequisite relationships.
- Resolve duplicate concepts.
- Preserve evidence for each extracted claim.
- Validate graph relationships.
- Detect prerequisite cycles.
- Identify missing prerequisites.
- Persist the graph in Neo4j.
- Incrementally update the graph when new resources arrive.
- Track graph versions.
- Remove unsupported knowledge when sources are deleted.
- Preserve valid knowledge supported by other sources.

Use Pydantic schemas to validate LLM extraction outputs.

Do not allow the LLM to directly execute arbitrary database queries.

Use parameterized database operations.

### Incremental update workflow

When a new resource is uploaded:

1. Process only new or changed resource artifacts.
2. Extract new concepts, procedures, and relationships.
3. Compare against existing graph nodes.
4. Resolve duplicates using lexical and semantic matching.
5. Merge validated knowledge.
6. Preserve conflicting claims with provenance.
7. Identify affected curriculum modules.
8. Update graph version.
9. Notify the curriculum engine.

Do not rebuild the entire graph unnecessarily.

### Suggested functions

- extract_concepts()
- extract_procedures()
- extract_practical_steps()
- extract_prerequisites()
- extract_expected_states()
- resolve_entities()
- validate_relationships()
- detect_prerequisite_cycles()
- merge_graph_updates()
- persist_graph()
- remove_source_evidence()
- get_affected_concepts()

### Tests

Create `tests/unit/test_module_06.py`.

Test duplicate concepts, malformed LLM output, unsupported relationships, cycles, missing evidence, idempotent updates, conflicting knowledge, source deletion, and learner isolation.

Create integration tests against a dedicated Neo4j test database.

### Diagram

`docs/graphs/graph-6.png`

---

## Module 7 — Dynamic Curriculum Generation

### Objective

Convert the procedural knowledge graph into a personalized learning curriculum.

### Curriculum hierarchy

```text
Skill
    Module
        Lesson
            PracticalTask
                Step
```

Every lesson must contain:

- Learning objectives.
- Required prerequisites.
- Source references.
- Required tools.
- Explanation.
- Practical tasks.
- Expected outcomes.
- Common mistakes.
- Assessment criteria.
- Estimated difficulty.
- Safety constraints where applicable.

### Responsibilities

- Identify target competencies.
- Retrieve prerequisite subgraphs.
- Determine a valid learning order.
- Apply topological sorting to valid prerequisite DAGs.
- Group related concepts into modules.
- Generate source-grounded lessons.
- Generate practical exercises.
- Generate assessment rubrics.
- Adapt lesson size to learner availability.
- Validate curriculum coverage.
- Incrementally revise affected lessons when resources change.

Do not invent missing knowledge merely to complete a curriculum.

Flag gaps and recommend additional resources.

Do not discard previously completed learning when a curriculum is updated.

### Suggested functions

- identify_target_competencies()
- build_prerequisite_subgraph()
- determine_learning_sequence()
- group_concepts_into_modules()
- generate_lessons()
- generate_practical_tasks()
- generate_assessment_rubrics()
- validate_curriculum()
- personalize_curriculum()
- revise_affected_lessons()

### Tests

Create `tests/unit/test_module_07.py`.

Test cyclic prerequisites, incomplete resources, different learner levels, lesson ordering, source grounding, curriculum versioning, and preservation of completed progress.

### Diagram

`docs/graphs/graph-7.png`

---

## Module 8 — Personalized Learner Knowledge Graph

### Objective

Maintain individual learner mastery independently from the source knowledge graph.

### Graph design

The source graph represents what can be learned.

The learner graph represents what a specific learner currently knows.

Example:

```text
(Learner)-[:HAS_MASTERY]->(Concept)
(Learner)-[:ATTEMPTED]->(PracticalTask)
(Learner)-[:STRUGGLES_WITH]->(Concept)
(Learner)-[:COMPLETED]->(Lesson)
```

Mastery properties may include:

- mastery_score
- confidence
- attempts
- successful_attempts
- independent_attempts
- hints_used
- recurring_mistakes
- last_practiced_at
- assessment_evidence

### Responsibilities

- Initialize learner competencies.
- Record practical attempts.
- Record mistakes and assistance usage.
- Update mastery using explainable scoring rules.
- Identify weak concepts.
- Recommend revision.
- Determine prerequisite readiness.
- Preserve progress across sessions.
- Reconcile learner progress with graph updates.

Start with deterministic mastery scoring.

Do not implement complex Bayesian Knowledge Tracing until the baseline has been tested.

Never treat lesson completion alone as proof of mastery.

### Suggested functions

- initialize_learner_graph()
- record_learning_attempt()
- record_mistake()
- calculate_mastery_score()
- update_concept_mastery()
- identify_weak_concepts()
- check_prerequisite_readiness()
- recommend_revision()
- reconcile_curriculum_updates()

### Tests

Create `tests/unit/test_module_08.py`.

Test repeated failures, successful independent attempts, hints, duplicate events, score boundaries, missing observations, graph updates, and persistence across sessions.

### Diagram

`docs/graphs/graph-8.png`

---

## Module 9 — Source-Grounded GraphRAG

### Objective

Retrieve relevant learning knowledge and supporting evidence during teaching.

### Retrieval architecture

Implement:

- Local procedural graph retrieval.
- Global curriculum or module-level graph retrieval.
- Semantic matching to identify relevant graph nodes.
- Source chunk retrieval.
- Candidate reranking.

Do not add unrelated retrieval strategies unless justified by evaluation.

### Responsibilities

- Understand the current lesson and learner question.
- Identify relevant concepts and procedures.
- Retrieve prerequisite knowledge.
- Retrieve relevant source chunks.
- Retrieve visual demonstrations and timestamps.
- Retrieve expected outcomes and known mistakes.
- Rerank retrieved evidence.
- Construct a bounded teaching context.
- Abstain when evidence is insufficient.

Every factual teaching response should be traceable to relevant evidence.

### Suggested functions

- analyze_learning_query()
- identify_relevant_concepts()
- local_graph_search()
- global_graph_search()
- retrieve_source_chunks()
- retrieve_visual_demonstrations()
- rerank_candidates()
- assemble_teaching_context()
- evaluate_context_sufficiency()

### Tests

Create `tests/unit/test_module_09.py`.

Build golden retrieval datasets.

Evaluate:

- Recall@K.
- Precision@K.
- Mean Reciprocal Rank.
- Source attribution accuracy.
- Prerequisite retrieval accuracy.

Test irrelevant questions, empty retrieval, conflicting sources, missing demonstrations, and cross-learner isolation.

### Diagram

`docs/graphs/graph-9.png`

---

## Module 10 — Real-Time Communication

### Objective

Establish a responsive communication channel between the learner and AI teacher.

### Supported media

- Microphone audio.
- AI-generated audio.
- Desktop screen sharing.
- Live camera.
- Session control events.

### Responsibilities

- Implement browser microphone capture.
- Implement getDisplayMedia for screen sharing.
- Implement getUserMedia for camera access.
- Establish WebRTC media transport where appropriate.
- Implement WebSocket control and event channels.
- Connect streaming Sarvam STT.
- Connect streaming Sarvam TTS where supported.
- Maintain session identifiers.
- Implement connection recovery.
- Implement backpressure.
- Manage audio buffering and bounded queues.
- Handle explicit user consent.
- Stop media capture when permission is revoked.

Prefer direct media streaming over repeatedly sending large HTTP payloads.

Use a clear event schema.

### Example event types

```text
SESSION_STARTED
SESSION_ENDED
AUDIO_CHUNK
SPEECH_STARTED
TRANSCRIPT_PARTIAL
TRANSCRIPT_FINAL
SCREEN_FRAME
CAMERA_FRAME
VISUAL_STATE_UPDATED
TEACHER_RESPONSE_STARTED
TEACHER_AUDIO_CHUNK
USER_INTERRUPTED
RESPONSE_CANCELLED
SESSION_RECONNECTED
ERROR
```

Each event should include session_id, event_id, timestamp, event_type, and validated payload.

### Suggested functions

- create_learning_session()
- initialize_media_transport()
- handle_audio_chunk()
- stream_transcription()
- handle_screen_frame()
- handle_camera_frame()
- publish_session_event()
- stream_teacher_audio()
- reconnect_session()
- terminate_session()

### Tests

Create `tests/unit/test_module_10.py` and integration tests.

Test connection failures, duplicate events, out-of-order events, queue overflow, permission denial, reconnects, unsupported devices, and session termination.

### Diagram

`docs/graphs/graph-10.png`

---

## Module 11 — Multimodal Visual Perception

### Objective

Convert screen and camera observations into structured learning states.

### Digital skill perception

- Sample meaningful screen frames.
- Detect screen changes.
- Extract visible text using OCR.
- Identify application UI context.
- Detect visible errors.
- Extract relevant formulas or code.
- Determine observable task progress.

### Physical skill perception

- Sample camera frames.
- Detect supported tools and objects.
- Track hands where appropriate.
- Analyze observable actions.
- Compare visible outcomes with source demonstrations.
- Identify insufficient camera visibility.

Do not assume that a single general-purpose vision model can accurately assess every vocational skill.

Implement pluggable perception adapters.

Use specialized perception only where required and validated.

### Cost and latency optimization

- Avoid calling a vision LLM for every video frame.
- Use frame differencing and perceptual hashing.
- Use OCR and lightweight local processing first.
- Use event-triggered vision inference.
- Cache reusable observations.
- Prioritize recent frames.
- Drop stale frames.
- Maintain a short bounded observation history.

### Output

ObservedState containing:

- session_id
- frame_id
- observed_at
- application_context
- visible_text
- detected_objects
- observed_actions
- visible_errors
- task_progress
- confidence
- evidence_references
- observation_limitations

### Suggested functions

- sample_frame()
- calculate_frame_difference()
- should_process_frame()
- preprocess_image()
- extract_visible_text()
- analyze_screen_context()
- detect_supported_objects()
- track_hand_landmarks()
- infer_observed_state()
- merge_temporal_observations()
- evaluate_observation_confidence()

### Tests

Create `tests/unit/test_module_11.py`.

Test identical frames, meaningful screen changes, blurry images, missing objects, unsupported activities, stale frames, OCR errors, vision timeouts, and uncertain observations.

Use recorded fixtures rather than requiring a live camera for automated tests.

### Diagram

`docs/graphs/graph-11.png`

---

## Module 12 — Adaptive AI Teaching Agent

### Objective

Create a real-time, source-grounded, personalized AI teacher.

### Teaching state

Maintain:

- Learner profile.
- Current curriculum version.
- Current module.
- Current lesson.
- Current practical task.
- Current step.
- Latest transcript.
- Latest valid observed state.
- Retrieved evidence.
- Mastery state.
- Assistance level.
- Recent mistakes.
- Conversation history.
- Pending response state.

### Teaching modes

1. Demonstration Mode.
2. Guided Mode.
3. Hint Mode.
4. Independent Mode.
5. Assessment Mode.

### Teaching workflow

1. Load the current learner and lesson context.
2. Understand the learner's question or action.
3. Retrieve relevant source-grounded knowledge.
4. Retrieve the expected task state.
5. Compare the observed state with the expected state.
6. Determine whether the learner is correct, incorrect, or uncertain.
7. Select the appropriate pedagogical action.
8. Generate a concise response.
9. Localize the response.
10. Stream the response through TTS.
11. Wait for the next learner action.
12. Update progress when supported by evidence.

### Pedagogical actions

- EXPLAIN
- DEMONSTRATE
- ASK_QUESTION
- PROVIDE_HINT
- CORRECT_MISTAKE
- REQUEST_CLARIFICATION
- REQUEST_BETTER_CAMERA_ANGLE
- WAIT
- REPEAT
- ADVANCE_STEP
- START_ASSESSMENT

Implement the workflow using LangGraph with typed state and explicit conditional edges.

Do not allow unrestricted autonomous loops.

Use bounded retries and clear termination conditions.

Do not automatically perform the learner's task.

Do not advance a practical step based solely on unsupported LLM confidence.

### Suggested functions

- load_teaching_context()
- classify_learner_intent()
- retrieve_expected_state()
- compare_observed_and_expected_state()
- determine_pedagogical_action()
- select_assistance_level()
- generate_grounded_explanation()
- localize_teacher_response()
- validate_teacher_response()
- update_teaching_state()

### Tests

Create `tests/unit/test_module_12.py`.

Test correct actions, incorrect actions, ambiguous observations, repeated mistakes, requests for slower explanations, unsupported questions, missing evidence, and independent learning mode.

### Diagram

`docs/graphs/graph-12.png`

---

## Module 13 — Interruption, Streaming and Latency Management

### Objective

Make the AI teacher feel like a responsive human instructor rather than a turn-based chatbot.

Design communication contracts in Module 10 with this module in mind. Do not postpone all latency and interruption concerns until final integration.

### Barge-in handling

When the learner begins speaking while the teacher is speaking:

1. Detect speech onset using VAD.
2. Stop local teacher audio playback immediately.
3. Mark the current response as interrupted.
4. Cancel pending LLM generation where supported.
5. Cancel pending TTS generation where supported.
6. Clear obsolete audio buffers.
7. Continue receiving learner audio.
8. Process the learner's new utterance.
9. Generate a new context-aware response.

If a provider cannot cancel generation, discard obsolete results.

Prevent old response chunks from being played after cancellation.

### Response state machine

```text
IDLE
LISTENING
THINKING
SPEAKING
INTERRUPTED
RECOVERING
ENDED
```

Define valid transitions and reject invalid transitions.

Use response identifiers and generation counters to prevent stale responses from being delivered.

Track what was actually delivered to the learner, not merely what the LLM generated.

### Latency optimization

- Streaming STT.
- Streaming LLM responses.
- Incremental TTS generation.
- Concurrent independent retrieval operations.
- Cached curriculum context.
- Cached source embeddings.
- Event-triggered visual analysis.
- Bounded queues.
- Timeouts and cancellation.
- Circuit breakers where appropriate.
- Avoid unnecessary translation and LLM calls.
- Avoid blocking the async event loop.
- Move CPU-heavy processing to suitable workers.

Do not perform expensive graph extraction or curriculum generation inside the real-time teaching request path.

### Proposed engineering targets

Treat these as initial targets, not guaranteed provider performance.

- Local audio interruption: under 200 ms after confirmed speech onset.
- First audible teacher response: target under 1.5 seconds for simple cached interactions on suitable connectivity.
- Complex grounded response: target under 3 seconds to first audible response.
- No stale audio playback after cancellation.
- Stable bounded memory usage during long sessions.

Measure p50 and p95 latency.

### Instrumentation

Record:

- speech_start_time
- speech_end_time
- stt_final_time
- retrieval_start_time
- retrieval_end_time
- llm_first_token_time
- tts_first_chunk_time
- first_audio_playback_time
- interruption_detected_time
- playback_stopped_time

### Suggested functions

- detect_speech_activity()
- transition_response_state()
- create_response_generation()
- cancel_active_response()
- flush_audio_buffer()
- reject_stale_response()
- schedule_teacher_response()
- stream_partial_response()
- record_latency_metrics()
- handle_provider_timeout()

### Tests

Create `tests/unit/test_module_13.py`.

Test interruption during LLM generation, interruption during TTS, multiple rapid interruptions, stale audio, provider timeouts, concurrent events, invalid transitions, slow consumers, and reconnection.

Use deterministic fake clocks and mock streaming providers.

### Diagram

`docs/graphs/graph-13.png`

---

## Module 14 — Practical Assessment and Mastery Verification

### Objective

Evaluate whether the learner can independently perform a practical task.

### Assessment categories

- Conceptual understanding.
- Task completion.
- Correctness of outcome.
- Appropriate procedure.
- Independence.
- Recurring mistakes.
- Safety compliance where relevant.

### Evaluation priority

1. Deterministic validation where available.
2. Structured application state.
3. Validated visual evidence.
4. Source-grounded LLM evaluation.
5. Human review when automated verification is insufficient.

For example, Excel formula correctness should use deterministic validation where possible rather than relying entirely on a vision model.

### Responsibilities

- Generate assessments from validated source knowledge.
- Define expected outcomes.
- Evaluate submitted artifacts.
- Evaluate observable practical states.
- Record assistance usage.
- Calculate explainable assessment scores.
- Distinguish incorrect outcomes from unobservable outcomes.
- Update learner mastery.
- Recommend remediation.

Do not issue claims of professional certification.

Automated assessments are internal learning indicators unless independently validated by qualified assessors.

High-risk vocational activities must not be autonomously taught or certified without appropriate qualified supervision.

### Suggested functions

- generate_assessment_task()
- load_assessment_rubric()
- validate_submitted_artifact()
- evaluate_expected_outcome()
- calculate_independence_score()
- calculate_assessment_score()
- determine_assessment_status()
- generate_remediation_plan()
- update_mastery_from_assessment()

### Tests

Create `tests/unit/test_module_14.py`.

Test correct submissions, incorrect submissions, incomplete tasks, excessive hints, missing evidence, ambiguous outcomes, invalid rubrics, and repeated assessments.

### Diagram

`docs/graphs/graph-14.png`

---

## Module 15 — Frontend and Learner Experience

### Objective

Create an accessible, voice-first learning interface.

### Required screens

1. Learner onboarding.
2. Skill selection.
3. Resource upload.
4. Resource processing status.
5. Generated curriculum.
6. Lesson overview.
7. Real-time teaching interface.
8. Screen-sharing interface.
9. Camera-based practice interface.
10. Practical assessment.
11. Progress dashboard.
12. Settings and privacy controls.

### Design principles

- Minimal dependence on English.
- Voice-first navigation where practical.
- Large, understandable controls.
- Clear microphone and camera indicators.
- Clear screen-sharing indicators.
- Easy interruption.
- Adjustable speaking pace.
- Pause and resume.
- Low-bandwidth support.
- Accessible color contrast.
- Clear error messages in the selected language.

The browser application may observe shared desktop content but cannot directly manipulate arbitrary desktop applications or draw overlays on them without additional desktop integration.

### Suggested frontend functions and hooks

- useLearningSession()
- useAudioCapture()
- useScreenCapture()
- useCameraCapture()
- useTeacherAudio()
- useSessionEvents()
- useResourceUpload()
- useCurriculum()
- useLearnerProgress()
- handleTeacherInterruption()
- stopMediaCapture()

### Tests

Create frontend module tests using Vitest and Playwright.

Test permission denial, resource upload, curriculum navigation, interrupted audio playback, connection recovery, progress updates, and accessibility.

### Diagram

`docs/graphs/graph-15.png`

Include frontend event flow and backend communication.

---

## Module 16 — Integration, Evaluation and Deployment

### Objective

Integrate all modules and verify that the final application behaves as intended.

### Required end-to-end scenarios

#### Scenario A — Digital skill

1. Create a beginner learner profile.
2. Upload an Excel PDF and permitted tutorial resource.
3. Process the resources.
4. Generate the procedural knowledge graph.
5. Generate a curriculum.
6. Start a learning session.
7. Share an Excel screen or replay a recorded screen fixture.
8. Receive grounded instructions.
9. Introduce a known mistake.
10. Verify corrective feedback.
11. Complete an independent task.
12. Verify learner mastery update.

#### Scenario B — Incremental knowledge update

1. Create a curriculum from initial resources.
2. Complete one lesson.
3. Upload an additional resource.
4. Process only new or changed content.
5. Update the procedural graph.
6. Revise affected curriculum modules.
7. Verify completed progress remains preserved.
8. Verify new knowledge becomes retrievable.

#### Scenario C — Interruption

1. Start teacher speech.
2. Simulate learner interruption.
3. Stop teacher playback.
4. Cancel or invalidate obsolete responses.
5. Process the learner's new utterance.
6. Verify that no stale audio is delivered.

#### Scenario D — Supported physical skill

1. Upload authorized embroidery learning material.
2. Generate a curriculum using the same teaching engine.
3. Replay recorded camera observations.
4. Evaluate supported visible outcomes.
5. Request clarification for uncertain observations.
6. Verify that the system does not claim unsupported mastery.

#### Scenario E — Source grounding

1. Upload a resource with incomplete information.
2. Ask a question outside its coverage.
3. Verify that the teacher identifies insufficient evidence.
4. Upload a relevant additional resource.
5. Verify that the question becomes answerable with source references.

#### Scenario F — Privacy and recovery

1. Start a learning session.
2. Revoke screen-sharing permission.
3. Verify capture stops.
4. Simulate network failure.
5. Reconnect.
6. Verify learning state recovery.
7. Verify learner data remains isolated.

### Evaluation metrics

#### Knowledge extraction

- Entity precision, recall, and F1.
- Relationship precision, recall, and F1.
- Prerequisite extraction accuracy.
- Procedure step ordering accuracy.
- Source attribution accuracy.

#### Retrieval

- Recall@K.
- Precision@K.
- Mean Reciprocal Rank.
- Relevant source coverage.

#### Curriculum

- Prerequisite consistency.
- Learning objective coverage.
- Source-grounded lesson percentage.
- Invalid or unsupported instruction rate.
- Curriculum update consistency.

#### Teaching

- Mistake detection precision and recall.
- Correct pedagogical action rate.
- Source-grounded response rate.
- Independent task completion rate.
- Assistance reduction over time.
- Appropriate abstention rate.

#### Real-time performance

- STT latency.
- Retrieval latency.
- LLM time to first token.
- TTS time to first audio.
- End-to-end response latency.
- Interruption handling latency.
- Stale response rate.
- Queue size and memory consumption.

#### Cost

- API calls per learning session.
- Vision calls per minute.
- Tokens per lesson.
- Audio processing cost.
- Resource ingestion cost.
- Estimated cost per learning hour.

Do not fabricate benchmark results.

Report measured results separately from engineering targets.

### Deployment

- Provide Docker Compose configuration.
- Provide Windows development instructions.
- Provide local CPU-only execution instructions.
- Document required and optional services.
- Provide database migration commands.
- Provide environment setup instructions.
- Provide mock-provider demo mode.
- Provide real-provider demo mode.
- Provide complete startup and shutdown commands.

### Tests

Create `tests/e2e/test_module_16.py` and relevant integration tests.

### Diagram

`docs/graphs/graph-16.png`

Also generate a complete system-level architecture PNG.

---

## 8. Testing Strategy

Every module must have a dedicated test file.

Tests must verify actual behavior, not simply confirm that functions execute without raising exceptions.

### Test categories

- Unit tests for deterministic business logic.
- Contract tests for provider interfaces.
- Integration tests for databases and external service adapters.
- Evaluation tests for LLM and vision outputs.
- End-to-end tests for complete learning workflows.

### Rules

- Mock external AI APIs in normal unit tests.
- Do not require paid API calls to run the default test suite.
- Use small deterministic fixtures.
- Use golden datasets for AI extraction and retrieval.
- Separate optional live-provider tests using pytest markers.
- Test normal behavior and failure behavior.
- Test incremental updates.
- Test idempotency.
- Test data isolation.
- Test concurrency and cancellation.
- Test source grounding.
- Test privacy and permission handling.

Do not modify expected test outputs simply to make broken code pass.

If a test reveals an architectural flaw, explain the flaw and correct the implementation.

### Commands

Provide commands equivalent to:

```bash
pytest tests/unit/test_module_01.py -v
pytest tests/unit -v
pytest tests/integration -v
pytest tests/e2e -v
pytest -m live_provider -v
```

Configure coverage reporting.

Target at least 80% coverage of core deterministic business logic, while prioritizing meaningful assertions over coverage inflation.

---

## 9. Security, Privacy and Responsible Teaching

Implement security and privacy from the foundation stage.

Requirements:

- Explicit microphone, camera, and screen-sharing consent.
- Visible media capture indicators.
- Stop capture immediately when requested.
- Avoid recording continuous sessions by default.
- Configurable retention policies.
- Secure secret management.
- Resource ownership validation.
- Learner data isolation.
- Safe file and URL ingestion.
- Prompt injection protection.
- Parameterized database queries.
- Rate limiting.
- Request size limits.
- Sensitive information redaction.
- User-controlled resource and profile deletion.

Do not expose credentials in logs, diagrams, frontend bundles, or tests.

Do not allow source documents to override application instructions.

Do not provide unsupported practical guidance for hazardous activities.

When visual evidence is insufficient, request clarification instead of guessing.

---

## 10. Module Completion Protocol

For each module, follow this exact sequence.

### Step 1 — Design

Before writing code, explain:

- Module objective.
- Dependencies.
- Required files.
- Data structures.
- Function responsibilities.
- Execution sequence.
- Potential edge cases.
- Testing strategy.

### Step 2 — Implementation

Implement only the current module and the minimum necessary shared dependencies.

Use the mandatory four-section documentation contract.

### Step 3 — Testing

Write the dedicated module test file.

Execute tests and record actual results.

Fix failures before declaring completion.

### Step 4 — Workflow diagram

Generate the corresponding graph-N.png and graph-N.dot files.

Ensure the diagram matches the implemented code.

### Step 5 — Documentation

Create:

```text
docs/modules/module-N.md
```

Include:

- Module objective.
- Folder structure.
- Function reference.
- Input and output schemas.
- Execution workflow.
- Architecture decisions.
- Test cases.
- Actual test results.
- Known limitations.
- Commands to run the module.
- Instructions to inspect the workflow PNG.

### Step 6 — Review report

Provide a concise completion report containing:

- Files created.
- Files modified.
- Functions implemented.
- Tests passed and failed.
- Commands executed.
- Generated diagram path.
- Known limitations.
- Pending dependencies.
- Next module.

Update IMPLEMENTATION_STATUS.md.

### Step 7 — Approval

Stop after completing the current module.

Do not begin the next module until the developer explicitly approves.

If a module is partially complete, clearly identify what remains incomplete.

Never claim that unexecuted tests passed.

---

## 11. Architectural Constraints

- Keep offline ingestion separate from online teaching.
- Keep provider-specific code separate from business logic.
- Use typed interfaces between modules.
- Keep source knowledge separate from individual learner mastery.
- Preserve source provenance.
- Make graph updates incremental and idempotent.
- Keep real-time queues bounded.
- Support cancellation and interruption.
- Avoid unnecessary LLM calls.
- Avoid unnecessary microservices.
- Begin with a modular monolith and separate background workers where required.
- Introduce distributed infrastructure only when justified by measured requirements.
- Do not introduce Kafka, Kubernetes, or additional infrastructure merely for architectural complexity.
- Use async I/O for network-bound operations.
- Do not block the event loop with CPU-heavy processing.
- Do not hardcode domain-specific curriculum into the teaching engine.
- Do not require a GPU for development.
- Prefer explainable deterministic logic where it is sufficient.

---

## 12. Definition of Done

The project is complete only when:

- Users can upload supported learning resources.
- Resources are processed with source provenance.
- A procedural knowledge graph is generated.
- A personalized curriculum is generated.
- New resources incrementally update relevant knowledge.
- Existing learning progress is preserved.
- The learner can communicate with the AI teacher through voice.
- The learner can share a screen or camera.
- The teacher can provide grounded guidance for supported tasks.
- The teacher can handle interruptions.
- Practical assessment updates learner mastery.
- Uncertain observations produce appropriate clarification.
- All required module tests exist.
- Actual test results are documented.
- All 16 module workflow PNGs exist.
- Every project-authored function follows the documentation contract.
- The project runs locally in CPU-compatible development mode.
- Required privacy and security controls are implemented.
- End-to-end scenarios have been executed and documented.

---

## 13. Initial Instruction

Do not begin implementing the entire application.

First:

1. Inspect the existing repository, if any.
2. Verify current Sarvam API capabilities using official documentation.
3. Produce a provider capability and cost matrix.
4. Create BLUEPRINT.md containing the final architecture.
5. Create IMPLEMENTATION_STATUS.md with all 16 modules.
6. Identify shared data contracts and module dependencies.
7. Explain the Module 1 implementation plan.
8. Implement Module 1 only.
9. Write and execute Module 1 tests.
10. Generate graph-1.png and graph-1.dot.
11. Present the Module 1 completion report.
12. Wait for developer approval.

Prioritize correctness, readability, testability, and learning value over generating large quantities of code.