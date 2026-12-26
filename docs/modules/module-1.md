# Module 1 — Project Foundation and Infrastructure

## 1. Module Objective

Module 1 establishes the clean, modular, production-oriented foundation for **HunarVerse AI**. It provides validated configuration, structured logging with secret redaction, consistent HTTP error handling, typed AI provider interfaces (following the Sarvam-first policy), deterministic mock providers for offline testing, a minimal FastAPI application with health/readiness endpoints, automated tests, and an execution workflow diagram.

---

## 2. Folder Structure & File Responsibilities

```text
HunarVerse AI/
├── backend/app/
│   ├── main.py                      # App factory, lifespan, request ID middleware, root route
│   ├── core/
│   │   ├── config.py                # Pydantic Settings, validation, caching
│   │   ├── logging.py               # Structured logging, request_id ContextVar, secret redaction
│   │   ├── exceptions.py            # Custom exceptions and FastAPI error handlers
│   │   └── dependencies.py          # Dependency injection helpers for settings & providers
│   ├── schemas/
│   │   ├── common.py                # ErrorResponse and RootInfoResponse
│   │   └── health.py                # HealthResponse, ReadinessResponse, DependencyStatus
│   ├── providers/
│   │   ├── interfaces/
│   │   │   ├── base.py              # 7 runtime-checkable Protocol interfaces
│   │   │   └── models.py            # Typed request/response models + ProviderMetadata
│   │   ├── mock/providers.py        # Deterministic offline mock implementations
│   │   ├── sarvam/__init__.py       # Placeholder for future live Sarvam integrations
│   │   ├── local/__init__.py        # Placeholder for future CPU-only local fallbacks
│   │   └── factory.py               # Provider selection & immutable ProviderRegistry
│   ├── api/health.py                # GET /health and GET /health/ready endpoints
│   └── modules/__init__.py          # Placeholder for future domain modules (2–14)
├── tests/
│   ├── conftest.py                  # Shared fixtures (cache isolation, mock settings, TestClient)
│   ├── unit/test_module_01.py       # Unit and API behavior tests
│   └── contracts/test_docstrings.py # AST contract test enforcing 4-section docstrings
├── scripts/generate_graphs.py       # Generates graph-1.dot and graph-1.png
└── docs/
    ├── provider_matrix.md           # Verified Sarvam & fallback capability matrix
    ├── graphs/graph-1.dot           # Graphviz DOT source
    ├── graphs/graph-1.png           # Rendered execution workflow diagram
    └── modules/module-1.md          # This document
```

---

## 3. Core Functions & Schemas

### Configuration (`backend/app/core/config.py`)
- `load_settings()` → Loads `AppSettings` from environment variables and `.env`, wrapping schema failures in `ConfigurationError`.
- `validate_configuration(settings)` → Enforces cross-field rules (e.g., `SARVAM_API_KEY` required when `ai_provider='sarvam'` and `mock_mode=False`).
- `get_settings()` → Cached loader combining `load_settings()` and `validate_configuration()`.

### Logging (`backend/app/core/logging.py`)
- `configure_logging(log_level)` → Sets up stdout structured formatting with timestamp, level, `req=<request_id>`, logger name, and message.
- `get_logger(name)` → Returns a logger under the `hunarverse.*` namespace.
- `redact_sensitive_data(text)` → Masks API keys, tokens, secrets, passwords, and Bearer tokens with `[REDACTED]`.

### Exceptions (`backend/app/core/exceptions.py`)
- Hierarchy: `HunarVerseError` → `ConfigurationError` (500), `ProviderError` (502), `ProviderTimeoutError` (504), `ValidationError` (422), `ResourceNotFoundError` (404).
- `build_error_response(...)` → Serializes `ErrorResponse` (`error_code`, `message`, `request_id`, `details`).
- `register_exception_handlers(app)` → Registers handlers for domain errors, FastAPI validation errors, and unexpected exceptions (never leaks tracebacks).

### Provider Layer (`backend/app/providers/`)
- 7 typed `Protocol` interfaces: `LLMProvider`, `SpeechToTextProvider`, `TextToSpeechProvider`, `OCRProvider`, `VisionProvider`, `EmbeddingProvider`, `TranslationProvider`.
- 7 deterministic mock implementations returning `ProviderMetadata(is_simulated=True)` and supporting `simulate_error`, `simulate_timeout`, and `simulated_delay_seconds`.
- `initialize_providers(settings)` → Returns immutable `ProviderRegistry`; rejects unimplemented or unsupported providers without silent fallback.

### FastAPI App (`backend/app/main.py` & `backend/app/api/health.py`)
- `create_application(settings)` → Application factory configuring lifespan, middleware, exception handlers, and routes.
- `GET /` → Service metadata (`RootInfoResponse`).
- `GET /health` → Liveness status (`HealthResponse`).
- `GET /health/ready` → Readiness status (`ReadinessResponse`) reporting only Module 1 dependencies (`configuration`, `provider_registry`).

---

## 4. Configuration Example

Copy `.env.example` to `.env`:

```env
APP_NAME=HunarVerse AI
APP_VERSION=0.1.0
ENVIRONMENT=development
DEBUG=true
HOST=127.0.0.1
PORT=8000
LOG_LEVEL=INFO
AI_PROVIDER=mock
MOCK_MODE=true
SARVAM_API_KEY=
EXTERNAL_REQUEST_TIMEOUT_SECONDS=30.0
MAX_RETRIES=2
RETRY_BACKOFF_SECONDS=0.5
```

---

## 5. Architectural Decisions

1. **Modular monolith on CPU-only Windows 11:** Keeps startup, debugging, and local testing lightweight with no required Docker/Kafka/GPU.
2. **Protocol-based provider interfaces:** Prevents domain modules from importing vendor SDKs directly.
3. **No silent provider fallback:** If a real provider is configured without credentials or before implementation, startup fails fast with `ConfigurationError`.
4. **AST-enforced docstring contract:** Every project-authored function, method, fixture, and test contains `Input:`, `Processing:`, `Output:`, and `Edge Cases Considered:`.

---

## 6. Setup & Execution Commands (Windows PowerShell)

```powershell
# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies (Module 1 only)
python -m pip install -e ".[dev]"

# Run unit & docstring contract tests
python -m pytest tests/unit/test_module_01.py -v
python -m pytest tests/contracts/test_docstrings.py -v

# Lint and format check
python -m ruff check backend tests scripts

# Regenerate workflow diagram
python scripts/generate_graphs.py

# Start FastAPI server (mock mode)
python -m uvicorn backend.app.main:app --reload
```

---

## 7. Workflow Diagram

See [graph-1.png](../graphs/graph-1.png) and its Graphviz DOT source [graph-1.dot](../graphs/graph-1.dot).

![Module 1 Workflow Diagram](../graphs/graph-1.png)

---

## 8. Actual Verification Results

Executed on 2026-12-26 using `.venv\Scripts\python.exe` (Python 3.11.9, Windows 11):

- `python -m pytest tests/unit/test_module_01.py -v` → **14 passed in 0.17s**
- `python -m pytest tests/contracts/test_docstrings.py -v` → **1 passed in 0.03s**
- `python -m ruff check backend tests` → **All checks passed!**
- `python scripts/generate_graphs.py` → Generated `docs/graphs/graph-1.dot` (4,667 bytes) and `docs/graphs/graph-1.png` (168,374 bytes)

## 9. Known Limitations

- Live Sarvam AI (`sarvamai` SDK) and local CPU model integrations are not yet implemented; only `mock` mode runs in Module 1.
- Database services (PostgreSQL, Neo4j, Redis) are documented for future modules and intentionally not connected or reported healthy in `/health/ready`.
- If Graphviz `dot.exe` is not installed on Windows, `scripts/generate_graphs.py` uses Pillow as a deterministic local renderer. You can install Graphviz via `winget install Graphviz.Graphviz` if desired.
