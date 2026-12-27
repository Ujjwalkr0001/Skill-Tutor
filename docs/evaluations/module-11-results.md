# Module 11 — Verification & Live Demo Results

## 1. Automated Tests & Lint
- **Ruff Lint:** `All checks passed!`
- **Pytest:** **`27 passed in 1.58s`** across:
  - `tests/unit/test_module_11.py` (`3/3`)
  - `tests/integration/test_module_11_curriculum.py` (`1/1`)
  - Protected regressions: `test_module_10.py` (`5/5`), `test_module_10_discovery.py` (`2/2`), `test_module_09.py` (`4/4`), `test_unseen_skill_generalization.py` (`3/3`), `test_module_08.py` (`4/4`), `test_amve_physical_skills.py` (`3/3`), `test_docstrings.py` (`1/1`).

## 2. Live End-to-End Demo (`M10 -> M11`, Real Sarvam + Tavily + YouTube, Zero Mocks)

| Skill Category | Goal | Latency | Readiness | Selected / Rejected | Competencies (DAG Errors) | Coverage |
|---|---|---|---|---|---|---|
| Physical | `embroidery` | `4,516.3 ms` | `PARTIALLY_VERIFIABLE` | `6 / 0` | `5` (`[]`) | `0 ok, 5 partial, 0 miss_demo, 5 miss_assess` |
| Language | `conversational French` | `4,255.0 ms` | `PARTIALLY_VERIFIABLE` | `2 / 4` | `4` (`[]`) | `0 ok, 4 partial, 4 miss_demo, 0 miss_assess` |
| Digital | `Excel for accounting` | `4,655.3 ms` | `TEACHING_READY` | `6 / 0` | `7` (`[]`) | `7 ok, 0 partial, 0 miss_demo, 0 miss_assess` |

## 3. Honest Limitations Observed
- Token-overlap relevance heuristic is sensitive to word-form variants (e.g., `"conversation"` vs `"conversational"` scored `0.325` against threshold `0.35`, filtering 2 valid French videos). Adding lightweight stemming or embedding similarity is a clear future refinement.
- Evidence classification currently operates on discovery metadata/snippets prior to full Module 04 ingestion.
- Additional background Gemma requests: **`0`**.
