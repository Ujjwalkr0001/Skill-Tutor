# Annotation Grounding Debug & Root Cause Report

## 1. Exact Root Cause (Excel Column `A` → `Draw` Tab)
The verbal instruction (*"Look at the upper-left part of the screen where A is written. That is Column A."*) was semantically correct. The wrong annotation on **`Draw`** was caused by **three concrete bugs in the OCR grounding stage** (`backend/app/modules/m07_10_visual_teaching/box_snapper.py` and `desktop-companion/annotation-overlay.js`):

1. **Single-character tokens dropped during indexing** (`build_indexed_word_boxes`, previously `if 2 <= len(text) <= 40`):
   - Column headers `"A"`, `"B"`, `"C"` and row numbers `"1"`, `"2"` were excluded from `id_map`, so the LLM could never pick the real Column `A` ID.
2. **Unconditional substring matching for 1–2 char labels** (`snap_label_to_exact_box`):
   - On the fresh path (`m07_5_demo/router.py`), `snap_label_to_exact_box(label="A", word_boxes=..., hint_bbox=None)` fell through to:
     `if "a" in str(b["text"]).strip().lower()` and picked `partial[0]`.
   - Because `"Draw"` contains `"a"` and appears at the top of OCR order, `"a" in "draw"` matched **TRUE** and snapped the highlight box to the **Draw** ribbon tab.
3. **Missing validation gate & double padding**:
   - No pre-render validation rejected `WINOCR_SUBSTRING`/`WINOCR_FUZZY` matches on short labels (`len <= 2`), stale frames, or invalid coordinates.
   - `box_snapper.py` applied normalized padding (`pad_x=0.006, pad_y=0.009`) and `annotation-overlay.js` applied a second hardcoded pixel pad (`padX=6, padY=5`).

## 2. Generalized Fixes Implemented
- [box_snapper.py](../../backend/app/modules/m07_10_visual_teaching/box_snapper.py):
  - `build_indexed_word_boxes()`: retains 1-character alphanumeric labels (`A`, `B`, `C`, `1`, `2`) while still filtering punctuation noise (`|`, `.`).
  - `snap_label_to_exact_box()`: **hard-blocks substring & fuzzy matching when `len(clean) <= 2`**; disambiguates duplicate exact matches using `_neighbor_score()` (e.g., `expected_neighbors=["B", "C"]`) and `hint_bbox`; returns `(None, "AMBIGUOUS_TARGET")` or `(None, "NONE")` instead of guessing blindly.
  - `filter_overlay_boxes()`: excludes OCR candidates inside known self-overlay regions.
  - `validate_grounding_box()`: explicit pre-render status gate (`GROUNDED`, `STALE_OBSERVATION`, `TARGET_NOT_FOUND`, `INVALID_COORDINATES`, `INCONSISTENT_TARGET`).
- [annotation-overlay.js](../../desktop-companion/annotation-overlay.js): eliminated duplicate pixel padding for pre-padded normalized boxes.
- [m07_5_demo/router.py](../../backend/app/modules/m07_5_demo/router.py) & [m12_checkpoint3/router.py](../../backend/app/modules/m12_checkpoint3/router.py): enforced `validate_grounding_box() == "GROUNDED"` before emitting any annotation.

## 3. Regression Verification
Run:
```powershell
.venv\Scripts\python.exe -m pytest -q tests/unit/test_annotation_grounding_regression.py tests/unit/test_box_snapper.py tests/contracts/test_docstrings.py
```
Result: **7 passed in 0.50s** • Ruff: **All checks passed**.

| Case | Baseline Behaviour | Post-Fix Verified Behaviour |
| :--- | :--- | :--- |
| Column `A` with `Draw` listed first | Substring `"a" in "draw"` → **wrongly highlighted `Draw`** | Exact match `WINOCR_EXACT` → **Column `A` grid header** (`ny1 >= 0.20`) |
| Column `A` absent from OCR | Substring `"a" in "draw"` → **wrongly highlighted `Draw`** | Honest abstention `(None, "NONE")` |
| Duplicate `A` (no neighbors/hint) | Picked first match blindly | Honest abstention `AMBIGUOUS_TARGET` |
| Duplicate `A` with `neighbors=["B","C"]` | Ignored neighbors | Picked grid Column `A` adjacent to `B`, `C` |
| `Draw` tab | `WINOCR_EXACT` | `WINOCR_EXACT` (ribbon `ny1 < 0.10`) |
| Previous overlay label `"A"` | Could match itself | Excluded by `filter_overlay_boxes()` |
| Stale frame hash / inverted box | Rendered blindly | Rejected (`STALE_OBSERVATION` / `INVALID_COORDINATES`) |

## 4. Honest Limitations
- Full live desktop Excel re-capture and DPI scaling matrix require your interactive Excel window; all deterministic unit tests and pipeline guards passed.
- Zero extra LLM/Gemma calls and zero continuous background polling were added.
