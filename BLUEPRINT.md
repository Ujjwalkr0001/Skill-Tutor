

## Module 28 — Intelligent Adaptive Pedagogical Reasoning Engine
- Trimmed `pedagogy.py` system prompt to `<4,000` chars with direct spontaneous-question handling and live-screen precedence over stale cached instructions.
- Replaced unconditional `SPONTANEOUS_QUESTION` advancement block in `lesson_runtime.py` with evidence-based progression validation while preserving `UNVERIFIABLE` skip safeguards and per-concept memory isolation.
- Added skill-agnostic `detect_stale_instruction_conflict()` wired to live OCR `visible_labels` in `/api/v1/demo/ask-live-stream`.
