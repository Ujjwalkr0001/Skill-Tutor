# AI Provider Capability Matrix

**Verification Date:** 2026-12-26  
**Official Sarvam Documentation:** https://docs.sarvam.ai/  
**Policy:** Sarvam AI is the preferred AI provider wherever suitable. Where Sarvam does not provide a suitable capability or when operating offline/without credits, free open-source local libraries or CPU-compatible open-weight models are used as fallbacks.

> [!NOTE]
> Module 1 establishes typed provider interfaces, deterministic mock implementations, and a provider factory. Live Sarvam API and local model integrations are deferred to their respective modules (Modules 4–14).

| Capability | Preferred Sarvam Product | Verified Model Identifier | API Availability | Streaming Support | Free-Tier Availability | Known Pricing / Limits | Free or Local Fallback | Hardware Requirements (Fallback) | Official Documentation URL | Verification Date | Verification Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Speech-to-Text (STT)** | Saaras | `saaras:v4` | REST & WebSocket | Yes (WebSocket real-time streaming) | ₹100 signup credits (universal, never expire) | Pay-as-you-go: 150 req/min (REST/streaming), 20 req/min (batch) | `faster-whisper` (CPU `int8`) / `whisper.cpp` | CPU-only (4–8 GB RAM for `small`/`base`) | https://docs.sarvam.ai/ | 2026-12-26 | Verified via `docs.sarvam.ai` |
| **Text-to-Speech (TTS)** | Bulbul | `bulbul:v4-flash`, `bulbul:v3` | REST & WebSocket | Yes (HTTP & WebSocket streaming) | ₹100 signup credits (universal, never expire) | Pay-as-you-go prepaid credits | `piper-tts` / `edge-tts` / `coqui-tts` | CPU-only (2–4 GB RAM) | https://docs.sarvam.ai/ | 2026-12-26 | Verified via `docs.sarvam.ai` |
| **LLM Reasoning & Chat** | Sarvam Token Factory | `sarvam-105b`, `sarvam-105b-conversations`, `sarvam-m` | OpenAI-compatible REST (`/v2/chat/completions`) | Yes (SSE) | ₹100 signup credits (universal, never expire) | Pay-as-you-go prepaid credits | `ollama` / `llama.cpp` with small quantized CPU models (e.g., Qwen2.5-3B) | CPU-only (8–16 GB RAM for 3B–7B GGUF) | https://docs.sarvam.ai/ | 2026-12-26 | Verified via `docs.sarvam.ai` |
| **Translation** | Mayura / Sarvam-Translate | `mayura:v1`, `sarvam-translate:v1` | REST | No (batch/single-turn REST) | ₹100 signup credits (universal, never expire) | Pay-as-you-go prepaid credits | `indictrans2` / `NLLB-200` (quantized CPU) | CPU-only (4–8 GB RAM) | https://docs.sarvam.ai/ | 2026-12-26 | Verified via `docs.sarvam.ai` |
| **Document OCR & Parsing** | Sarvam Vision | `sarvam-vision` / `sarvam-vision-v1` (Vision 2.1) | REST | No | ₹100 signup credits (universal, never expire) | Pay-as-you-go prepaid credits | `PyMuPDF` + `Tesseract` / `PaddleOCR` | CPU-only (2–4 GB RAM) | https://docs.sarvam.ai/ | 2026-12-26 | Verified via `docs.sarvam.ai` |
| **Image Understanding (Live Vision)** | Sarvam Vision | `sarvam-vision` (document-focused; general live scene/screen understanding unverified) | REST (document-focused) | Unverified for live video frames | ₹100 signup credits (universal, never expire) | Pay-as-you-go prepaid credits | `OpenCV` + `MediaPipe` + lightweight local VLM / verified free-tier VLM | CPU-only (4–8 GB RAM) | https://docs.sarvam.ai/ | 2026-12-26 | Partially Verified (document OCR verified; live scene VLM unconfigured) |
| **Embeddings** | Sarvam Embeddings | `embeddinggemma-2` (768-dim unit vectors, `/v2/embeddings`) | OpenAI-compatible REST (`/v2/embeddings`) | N/A | ₹100 signup credits (universal, never expire) | Pay-as-you-go prepaid credits | `sentence-transformers` (e.g., `paraphrase-multilingual-MiniLM-L12-v2`) | CPU-only (2–4 GB RAM) | https://docs.sarvam.ai/ | 2026-12-26 | Verified via `docs.sarvam.ai` |

## Module 3 — Media Inspection & YouTube Acquisition Status

| Capability | Provider / Tool | Status | Notes |
|---|---|---|---|
| **Local Media Metadata Inspection** | `ffprobe` (FFmpeg 7.1.1) | **Installed & Active** | Safe argument-list invocation with timeout (`media_inspector.py`). |
| **YouTube Metadata Provider** | `YouTubeMetadataProvider` interface + `MockYouTubeMetadataProvider` | **Interface + Mock** | Live YouTube Data API not configured in Module 3. |
| **Authorized Video Media Acquisition** | `MediaAcquisitionProvider` interface + `MockMediaAcquisitionProvider` | **Interface + Mock (Disabled by default)** | `YOUTUBE_MEDIA_ACQUISITION_ENABLED=false`; no unauthorized downloader enabled. |
| **Transcript / Caption Acquisition** | `TranscriptAcquisitionProvider` interface + `MockTranscriptAcquisitionProvider` + `subtitle_parser.py` | **Parser Real / Provider Mock** | Real WebVTT/SRT/JSON parsing implemented; live caption fetcher deferred. |

## Module 4 — Multimodal Ingestion & Perception Providers

| Capability | Preferred / Selected | License / Hardware | Status | Notes |
|---|---|---|---|---|
| **PDF Text & Structure** | PyMuPDF (`fitz`) / pypdf fallback | AGPL/MIT, CPU-only | **Optional / Lazy** | Not auto-downloaded at startup; mock/fallback reported explicitly if absent. |
| **Image Preprocessing & Quality** | Pillow (`PIL`) | HPND, CPU-only | **Installed & Active** | EXIF orientation, resizing, coordinate transform tracking, sharpness/blur estimation. |
| **Audio Extraction** | FFmpeg 7.1.1 | LGPL/GPL, CPU-only | **Installed & Active** | Safe argument-list invocation with timeout. |
| **Speech Transcription (STT)** | Sarvam Saaras (`saaras:v4`) / `SpeechToTextProvider` | API / local `faster-whisper` fallback | **Interface + Mock** | Live Sarvam calls not executed in default test suite. |
| **OCR / Screen Text** | Sarvam Vision (`sarvam-vision`) / Tesseract / PaddleOCR | API / CPU-only | **Interface + Mock** | Preserves original-language text & bounding boxes when supported. |
| **Object Detection** | Lightweight YOLO / open-vocabulary detector | Optional CPU/ONNX | **Interface + Explicit Unsupported/Mock** | No large weights auto-downloaded; never fabricates detections. |
| **Hand & Pose Landmarks** | MediaPipe | Apache 2.0, CPU-only | **Interface + Explicit Unsupported/Mock** | Lazy optional loading. |
| **Segmentation & Contours** | OpenCV / lightweight segmentation | Apache 2.0, CPU-only | **Interface + Explicit Unsupported/Mock** | Lazy optional loading. |
| **Vision-Language Analysis** | Sarvam-supported VLM (unverified for live scene) / free-tier or local VLM | API / CPU-only | **Interface + Mock** | VLM descriptions kept distinct from detector measurements. |

## Module 7 — Vector Database Provider Status

| Capability | Provider / Tool | Free-Tier Limits | Auth / Config | Verification Date | Status |
|---|---|---|---|---|---|
| **Primary Cloud Vector DB** | Neon PostgreSQL `pgvector 0.8.7` | Free tier included, **no credit/debit card required** | Reuses `POSTGRES_DSN` (`VECTOR_STORE_PROVIDER=pgvector`) | 2026-12-26 | **Live Verified on Neon `test` & `prod` availability** |
| **Evaluated & Rejected** | Qdrant Cloud | 1 GB RAM / 4 GB disk, but **requires payment card verification** | Rejected per no-card free-tier requirement | 2026-12-26 | **Removed** |
| **Local Vector DB Fallback** | `FAISSVectorStore` (`faiss-cpu`) | Unlimited local disk | `VECTOR_STORE_PROVIDER=faiss` | 2026-12-26 | **Implemented & Tested Offline** |
| **Automated Test Store** | `MockVectorStore` (in-memory) | Unlimited | `VECTOR_STORE_PROVIDER=mock` | 2026-12-26 | **Implemented & Tested** |

## Notes on Unverified Details & Rate Limits

- **Rate Limits & Quotas:** Exhausting signup or prepaid credits returns HTTP `402 (insufficient_quota_error)`. Exceeding throughput returns HTTP `429 Too Many Requests` with a `Retry-After` header.
- **No Unapproved Paid Services:** No additional paid external APIs are configured.
- **Local-First Testing:** All automated tests in Module 1 run against deterministic `mock` providers with zero network calls.
