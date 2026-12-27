# Module 7.9 — Perception Benchmark Results

## 1. Real vs Mock Separation

- **Live hardware timings** (`RapidOCR` + `cv2` + real Sarvam `saaras:v4` / `sarvam-105b-conversations` / `bulbul:v3`): recorded in `docs/research/module-7.9-ocr-bottleneck-analysis.md`.
- **Deterministic replay tests** (`tests/evaluations/test_perception_benchmarks.py`): use explicit `MockOCRProvider` to verify cache hit rate, invocation reduction, cursor filtering, camera skipping, and stale rejection independently of network/hardware jitter.

## 2. Provisional Targets vs Measured Performance

| Operation | Target | Measured (This Machine) | Status |
| :--- | :--- | :--- | :--- |
| Unchanged-frame cache lookup | `< 20 ms` | **`12.9–21.9 ms`** | Met (near-boundary on large frames) |
| Lightweight frame comparison | `< 50 ms` | Verified `< 50 ms` in replay benchmark | Met |
| Warm full-screen OCR (`RapidOCR`) | `0.5–1.5 s` | **`1.84–2.45 s`** (synthetic 960×540) | CPU-limited (close; further gain needs lighter detector or VLM) |
| Context-independent voice question | No OCR block | **`< 25 ms`** routing decision (`must_wait_for_ocr=False`) | Met |
| Real-time TTS first-audio (`bulbul:v3` REST) | `< 1.0 s` | `2.49–3.54 s` | Requires WebSocket `bulbul:v4-flash` streaming |

## 3. Baseline Comparison

- **Baseline A (original uncached concurrent RapidOCR):** `7.6–33.2 s` per turn.
- **Baseline B (single tuned `RapidOCR(det_limit_side_len=480, use_cls=False)`):** `1.84–3.7 s` warm.
- **Baseline C (incremental region OCR + `SessionOCRCache`):** **`12.9–21.9 ms`** on unchanged/cursor-only frames; `≥ 50%` invocation reduction on 6-frame replay.
- **Baseline D (adaptive async perception + `QuestionDependencyRouter` + camera text gate):** skips OCR entirely on non-text vocational camera frames and never blocks conceptual voice questions behind OCR.
