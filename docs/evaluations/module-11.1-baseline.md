# Module 11.1 — Preimplementation Baseline

- **Baseline Tests:** `27 passed in 1.58s` (`test_module_11.py`, `test_module_11_curriculum.py`, `test_module_10.py`, `test_module_10_discovery.py`, `test_module_09.py`, `test_unseen_skill_generalization.py`, `test_module_08.py`, `test_amve_physical_skills.py`, `test_docstrings.py`).
- **Known Baseline Defect (Regression Case):**
  - Learning goal: `Conversational French`
  - Resource: `Learn to speak French in 5 minutes - a dialogue for beginners` / `Simple French Conversation for Beginners`
  - Old token-overlap score: `0.325` (< `0.35` threshold) → **falsely rejected**.
- **Known Baseline Defect (Readiness Overstatement):**
  - `Excel for accounting` reached `TEACHING_READY` from discovery snippets without acquired/ingested content.
- **Additional Background Gemma Calls:** `0`.
