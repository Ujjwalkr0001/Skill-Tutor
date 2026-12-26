# HunarVerse AI — System Blueprint

## 1. Project Vision

HunarVerse AI is a source-grounded, multilingual, multimodal, personalized AI learning and apprenticeship platform. It is designed primarily to empower women from Tier 2 and Tier 3 Indian cities to acquire digital, technical, and vocational skills in their native languages.

Core pedagogical principles:
- **Teach, do not do for the learner:** The AI teacher guides learners through observable steps, catches mistakes, and verifies independent mastery rather than performing tasks on their behalf.
- **Skill-agnostic architecture:** The core platform supports any skill domain (tailoring, spreadsheet mastery, accounting, web design, electronics, etc.) without hardcoding domain logic.
- **Source-grounded truth:** Uploaded learning resources (PDFs, images, videos, YouTube links, websites) are the primary knowledge source, with explicit conflict, safety, and unsupported-claim checks.

---

## 2. Overall Architecture

HunarVerse AI follows a **modular monolith** architecture during its initial phases to maximize clarity, testability, and local CPU-only development velocity on Windows 11.

```text
+-------------------------------------------------------------------+
|                     Future React + TypeScript UI                  |
+-------------------------------------------------------------------+
                                  |
                         REST / WebSockets / WebRTC
                                  |
+-------------------------------------------------------------------+
|                        FastAPI Application                        |
|  +------------------+  +------------------+  +-----------------+  |
|  | Core Infrastructure|  |  Domain Modules  |  | Provider Layer  |  |
|  | - Config         |  |  (Modules 2-14)  |  | - Interfaces    |  |
|  | - Logging        |  |  - Profiles      |  | - Mock          |  |
|  | - Exceptions     |  |  - Ingestion     |  | - Sarvam        |  |
|  | - Request ID MW  |  |  - GraphRAG      |  | - Local CPU     |  |
|  +------------------+  +------------------+  +-----------------+  |
+-------------------------------------------------------------------+
          |                      |                      |
+-------------------+  +-------------------+  +-------------------+
| PostgreSQL (State)|  | Neo4j + FAISS (KG)|  | Redis (Sessions)  |
+-------------------+  +-------------------+  +-------------------+
```

---

## 3. Revised Complete System Architecture (Modules 01–20)

| Module | Responsibility |
|---|---|
| **01** | Project Foundation (config, logging, exceptions, provider interfaces, FastAPI health) |
| **02** | Learner Profile and Personalization (identity, preferences, goals, consent, `LearnerContext`) |
| **03** | Resource Management and Acquisition (streaming uploads, storage, URL/YouTube policy, job queue, `VideoProcessingInput`) |
| **04** | Multimodal Ingestion and Reference Evidence Extraction (extraction planning, extractors, shared perception contracts, alignment, `SourceArtifact`, `ReferenceFeatureState`, `ProceduralCandidate`) |
| **05** | Multimodal Knowledge Processing and Indexing (semantic chunking, embeddings, FAISS vector indexing) |
| **06** | Procedural Knowledge Graph and Expected State Generation (Neo4j graph construction, prerequisite checks, `ExpectedState`) |
| **07** | Personalized Curriculum and Learning Path Generation (Skill → Module → Lesson → Practical Task → Step) |
| **08** | Dynamic Verification Strategy Planner and Tool Registry (selects PROCEDURAL/SEMANTIC/GEOMETRIC/MATHEMATICAL/TEMPORAL/FUNCTIONAL/LOGICAL/ACOUSTIC/VISUAL) |
| **09** | Dynamic Loss Function Generation, Validation and Optimization (generates & validates $L(E, O) = \sum w_i \cdot \text{loss}_i(E_i, O_i)$) |
| **10** | Source-Grounded Multimodal GraphRAG (hybrid graph + vector retrieval with strict provenance) |
| **11** | Real-Time Communication and Media Streaming (WebRTC/WebSockets for voice, camera, screen sharing) |
| **12** | Dynamic Perception and Observed State Generation (reuses Module 4 perception interfaces for `ObservedFeatureState`) |
| **13** | Procedural State Recognition and Context Assembly (tracks active step and observable UI/physical state) |
| **14** | Hybrid Verification and Error Localization (compares `ExpectedState` vs `ObservedFeatureState`) |
| **15** | Adaptive Teaching and Corrective Feedback (LangGraph teaching agent, native-language coaching) |
| **16** | Personal Knowledge Graph and Knowledge Tracing (per-learner mastery, weaknesses, mistakes, pace) |
| **17** | Low-Latency Optimization and Interruption Handling (barge-in, caching, streaming) |
| **18** | Practical Assessment and Mastery Evaluation (independent task verification) |
| **19** | Frontend and Interactive Learning Experience (React + TypeScript accessible multilingual UI) |
| **20** | System Integration, Evaluation and Deployment (end-to-end benchmarks, latency profiling, deployment) |

### 3.1 Evidence-First & Modality-Independent Verification Principles

- **Modality Independence:** Expected learning resources and observed learner behavior do not need the same modality (e.g., PDF instructions vs. live PowerPoint screen, reference embroidery video vs. live camera feed).
- **Dynamic Verification Strategies:** Future planners select one or more of `PROCEDURAL`, `SEMANTIC`, `GEOMETRIC`, `MATHEMATICAL`, `TEMPORAL`, `FUNCTIONAL`, `LOGICAL`, `ACOUSTIC`, `VISUAL`.
- **Evidence Separation:** Directly extracted observations, deterministic measurements, model-inferred descriptions, resource-stated instructions, and unobservable limitations are always kept distinct.

### 3.2 Future Dynamic Loss Function Architecture (Modules 08–09, Not Implemented in Module 04)

For tasks requiring mathematical verification, a future planner composes a validated discrepancy function:

$$L(E, O) = \sum w_i \cdot \text{loss}_i(E_i, O_i)$$

where $E$ represents expected reference features, $O$ represents observed learner features, $\text{loss}_i$ is a task-specific discrepancy primitive (Euclidean distance, angular difference, distance ratios, contour comparison, symmetry, temporal alignment, functional/logical constraints), and $w_i$ is a validated importance weight. Every generated strategy must pass schema, mathematical, tool-availability, evidence-sufficiency, positive/negative test, robustness, and latency validation.

---

## 4. Offline Knowledge Processing Pipeline (Future Modules 3–7)

1. **Ingestion & Unified Contract (Module 3 → Module 4):** Uploaded videos and acquired YouTube videos both converge into `VideoProcessingInput`:

```text
VideoProcessingInput
        |
        +---------------------------+
        |                           |
        v                           v
Audio Pipeline              Visual Pipeline
Use existing transcript     Inspect video frames
or extract audio (FFmpeg)   Adaptive keyframe selection
Sarvam Saaras STT           OCR + Vision LLM
        |                           |
        +-------------+-------------+
                      |
                      v
          Temporal Multimodal Alignment
                      |
                      v
             Unified SourceArtifact
```

2. **Multimodal Extraction:** Text, OCR (Sarvam Vision / Tesseract), transcripts (Saaras / Whisper), and adaptive key frames are extracted.
3. **Knowledge Processing:** Facts, procedures, prerequisites, and common pitfalls are normalized and checked against contradictions or unsafe instructions.
4. **Graph & Vector Indexing:** Procedural steps and concepts are written to Neo4j; dense embeddings are indexed in FAISS.
5. **Incremental Curriculum Update:** New resources incrementally update the procedural graph and regenerate affected curriculum units.

---

## 5. Online Real-Time Teaching Pipeline (Future Modules 8–14)

1. **Audio & Visual Input:** Learner speaks in a native language (WebRTC/WebSocket) while sharing screen or camera frames.
2. **Perception & Transcription:** Streaming STT (`saaras:v4` or local fallback) + visual frame analysis detect learner actions and observable mistakes.
3. **Grounded Retrieval:** GraphRAG queries the procedural KG and learner KG to fetch relevant steps and past mistake patterns.
4. **Adaptive Teaching Response:** LangGraph teaching agent formulates concise, encouraging, corrective guidance in the learner's language.
5. **Streaming Speech Output:** Streaming TTS (`bulbul:v4-flash` or local fallback) delivers audio with interruption (barge-in) support.
6. **Mastery Update:** Independent practical assessment evidence updates the learner knowledge graph.

---

## 6. Provider Abstraction Strategy

- **Sarvam-First Policy:** Sarvam AI is the primary provider for Indian-language STT, TTS, LLM reasoning, translation, document OCR, and embeddings.
- **Zero Vendor Lock-In in Domain Logic:** All domain modules depend strictly on typed Python `Protocol` / ABC interfaces in `backend/app/providers/interfaces/`.
- **Deterministic Mock Mode:** Every capability has a credential-free, offline mock implementation for automated testing and local development.
- **No Silent Fallbacks:** The provider factory explicitly validates configuration and fails clearly if a selected real provider lacks required credentials.

---

## 7. Source-Grounding Strategy

- Every extracted concept and procedural step retains a `source_id`, page/timestamp/frame reference, and confidence score.
- Contradictory, incomplete, or unsafe instructions from uploaded materials are flagged rather than treated as authoritative truth.
- Teaching responses and assessments cite grounded procedural steps rather than hallucinating unverified procedures.

---

## 8. Future Learner Knowledge Graph Strategy

- Separate from the **Procedural Knowledge Graph** (what the skill requires), each learner has a **Learner Knowledge Graph** tracking:
  - Concept & step mastery levels.
  - Observed mistake frequencies and patterns.
  - Preferred explanation modalities and pacing.
  - Completed practical assessments and evidence links.

---

## 9. Security and Privacy Principles

- **Secret Hygiene:** API keys and credentials are loaded exclusively from environment variables / `.env`, never hardcoded, and automatically redacted from logs and error responses.
- **Minimal Exposure:** Internal stack traces and raw provider payloads are never exposed to API clients.
- **Learner Data Protection:** Future learner media (voice, camera, screen frames) will be processed with explicit consent, minimal retention, and strict access boundaries.
