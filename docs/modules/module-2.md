# Module 2 — Learner Profile and Personalization Foundation

## 1. Module Objective

Module 2 establishes persistent learner identity, language and pacing preferences, multi-skill learning goals, privacy/media consent defaults, authentication with strict data isolation, and the `LearnerContext` read model consumed by future curriculum, GraphRAG, and adaptive teaching modules.

## 2. Dependencies on Module 1

- Configuration (`AppSettings`, `validate_configuration`)
- Structured logging (`configure_logging`, `redact_sensitive_data`)
- Exception hierarchy (`ValidationError`, `ConflictError`, `UnauthorizedError`, `ForbiddenError`, `ResourceNotFoundError`) and uniform `ErrorResponse`
- FastAPI application factory and lifespan (`backend/app/main.py`)

## 3. Folder Structure & File Responsibilities

- `backend/app/core/database.py` — Async SQLAlchemy 2.x engine, session factory, connection probe, cleanup
- `backend/app/migrations/` — Alembic async environment and initial migration `0001_create_learner_profile_tables.py`
- `backend/app/modules/m02_learner_profile/`
  - `enums.py` — `SpeakingPace`, `ExplanationDetail`, `LearningModality`, `ConnectivityPreference`, `SkillLevel`, `GoalStatus`
  - `models.py` — `Learner`, `LearnerPreferences`, `LearningGoal`, `ConsentPreferences`
  - `schemas.py` — Pydantic v2 request/response models and `LearnerContext`
  - `validators.py` — BCP-47 language normalization, availability validation, weekly minutes calculation, goal status transitions
  - `repository.py` — Pure async SQLAlchemy data access (`LearnerRepository`)
  - `auth.py` — Argon2id password hashing, PyJWT access tokens, `get_current_learner()`, `validate_resource_ownership()`
  - `context_builder.py` — Assembles `LearnerContext` with `is_mastery_verified=False`
  - `service.py` — Business logic and transactional orchestration (`LearnerProfileService`)
  - `router.py` — REST API endpoints under `/api/v1/learners`

## 4. Database Schema

Four normalized tables (created via Alembic migration `0001_m02_learner_profile`):

1. **`learners`**: `learner_id` (UUID PK), `email` (unique indexed), `password_hash`, `display_name`, `is_active`, `created_at`, `updated_at`
2. **`learner_preferences`**: `learner_id` (PK/FK CASCADE), `preferred_language`, `secondary_languages` (JSON), `speaking_pace`, `explanation_detail`, `preferred_learning_modality`, `daily_available_minutes`, `learning_days_per_week`, `accessibility_preferences` (JSON), `connectivity_preference`, `updated_at`
3. **`learning_goals`**: `goal_id` (UUID PK), `learner_id` (FK CASCADE, indexed), `skill_name`, `goal_description`, `self_reported_skill_level`, `desired_skill_level`, `prior_experience_notes`, `learning_objective`, `priority`, `status`, `created_at`, `updated_at`
4. **`consent_preferences`**: `learner_id` (PK/FK CASCADE), `microphone_preference` (default false), `camera_preference` (default false), `screen_sharing_preference` (default false), `recording_preference` (default false), `updated_at`

### SQLite vs. PostgreSQL Notes (Unit vs. Integration Testing)
- Unit tests (`tests/unit/test_module_02.py`) use in-memory async SQLite (`sqlite+aiosqlite:///:memory:`).
- Differences from PostgreSQL 17: SQLite stores UUIDs/enums as text affinities, does not enforce strict string length limits, and does not enforce foreign-key cascades unless `PRAGMA foreign_keys=ON` is enabled. Real PostgreSQL behavior is tested in `tests/integration/test_module_02_database.py` using `TEST_POSTGRES_DSN`.

## 5. Authentication & Data Isolation Design

- **Password hashing:** Argon2id via `argon2-cffi` (no plaintext storage, no custom crypto).
- **Access tokens:** Signed JWTs via `PyJWT` containing only `sub` (`learner_id`), `iat`, and `exp`.
- **Ownership enforcement:** Every `/me/*` endpoint resolves identity exclusively from the verified JWT—never from a client-supplied `learner_id`. Cross-learner goal access returns `403 Forbidden`.
- **Account deactivation:** `DELETE /api/v1/learners/me` marks `is_active = False` (soft deactivation). Future modules will subscribe to full deletion workflows; Module 2 does not claim to delete unimplemented knowledge graphs, resources, or recordings.

## 6. Setup, Migration & Execution Commands (PowerShell)

Add the following to `.env` before running PostgreSQL migrations and integration tests:

```env
POSTGRES_DSN=postgresql+asyncpg://<user>:<password>@localhost:5432/hunarverse_dev
TEST_POSTGRES_DSN=postgresql+asyncpg://<user>:<password>@localhost:5432/hunarverse_test
JWT_SECRET_KEY=<random-32+-character-secret>
```

```powershell
# Run Alembic migration
.\.venv\Scripts\python.exe -m alembic upgrade head

# Run unit, regression, and docstring contract tests
.\.venv\Scripts\python.exe -m pytest tests/unit/test_module_01.py -v
.\.venv\Scripts\python.exe -m pytest tests/unit/test_module_02.py -v
.\.venv\Scripts\python.exe -m pytest tests/contracts/test_docstrings.py -v

# Run PostgreSQL integration tests (requires TEST_POSTGRES_DSN in .env)
.\.venv\Scripts\python.exe -m pytest tests/integration/test_module_02_database.py -v

# Generate Module 2 workflow diagram
.\.venv\Scripts\python.exe -m scripts.generate_graph_2
```

## 7. Workflow Diagram

![Module 2 Workflow Diagram](../graphs/graph-2.png)

Source: [graph-2.dot](../graphs/graph-2.dot)

## 8. Actual Test Results (2026-12-26)

- `alembic upgrade head` (live Neon PostgreSQL `production` branch): **Succeeded** (`0001_m02_learner_profile`)
- `test_module_02_database.py` (live Neon PostgreSQL `test` branch): **1 passed in 12.12s** (0 warnings)
- `test_module_01.py` (regression): **14 passed**
- `test_module_02.py` (unit/API on SQLite async): **9 passed**
- `test_docstrings.py` (AST docstring contract): **1 passed**
- `ruff check backend tests`: **All checks passed!**

## 9. Known Limitations

- Consent flags persist preferences only; browser/device media capture permissions are handled in future real-time communication modules.
- No LLM-based skill assessment or goal parsing is active in Module 2.
