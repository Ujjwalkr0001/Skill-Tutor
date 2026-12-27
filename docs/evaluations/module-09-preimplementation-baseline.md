# Module 09 — Preimplementation Regression Baseline

## 1. Automated Baseline (Verified Before Module 09 Code)

| Check | Command | Result |
|---|---|---|
| Git Checkpoint | `git log -n 1 --oneline` | `571f300 upto module 7.10` (plus verified local Module 08 AMVE files) |
| Module 08 Unit + Integration + AST Docstring Contract | `pytest tests/contracts/test_docstrings.py tests/unit/test_module_08.py tests/integration/test_amve_physical_skills.py -v` | **8 passed in 0.51s** |
| Ruff Lint (Module 08) | `ruff check backend/app/modules/m08_skill_verification` | **All checks passed!** |
| Camera Live Smoke Test | `serve_camera_test_page()` + `execute_verification_frame()` | `html=200`, `verdict=CORRECT`, `circ=0.8983`, `spoken="Bahut badhiya! Bilkul sahi banaya hai."` |
| Live Manual Camera + Sarvam Voice | `http://127.0.0.1:8000/api/v1/amve/camera-test` | Confirmed working by developer (`camera + mic -> Saaras v4 -> Gemma 4 -> Bulbul v4 Flash WS`) |

## 2. Protected Golden Regression Cases

1. Correctly drawn circle -> `CORRECT` (low circularity loss, green ROI outline).
2. Deformed/open circle -> `INCORRECT` / `PARTIALLY_CORRECT` with localized `ERROR_REGION`.
3. Correctly written `A` with crossbar -> `CORRECT`.
4. `A` missing crossbar -> `INCORRECT` (`CRITICAL_CONSTRAINT_VIOLATION`, critical override active).
5. `B` when `A` expected -> `INCORRECT` (critical `char_is_a` constraint fails regardless of average loss).
6. Blank / missing evidence frame -> `INSUFFICIENT_EVIDENCE` (never assigned zero loss).
7. Digital tutor path (`POST /api/v1/demo/ask-live`) -> untouched, zero added background Gemma calls.
8. Feature flag default -> `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false` routes known skills straight to existing Module 08 path.
