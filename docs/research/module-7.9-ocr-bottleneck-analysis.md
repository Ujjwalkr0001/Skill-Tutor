# Module 7.9 — OCR Bottleneck Analysis (Measured Evidence)

## 1. Confirmed Root Causes

Measurements collected directly on the development CPU-only Windows 11 laptop using live `/api/v1/demo/ask-live` logs and controlled Python micro-benchmarks:

| Root Cause | Measured Evidence | Impact |
| :--- | :--- | :--- |
| Concurrent ONNX OCR thread contention | 2 concurrent `RapidOCR` calls (`frame_start` + `frame_end`) + 2s background `live-tick` | `33,217.5 ms` worst-case OCR delay |
| Uncached repeated inference | `frame_hash` was previously computed *after* OCR ran | `5,366–10,651 ms` spent re-reading unchanged frames |
| Default `det_limit_side_len` + `use_cls=True` | Default RapidOCR runs `det` + angle `cls` + `rec` | `2,452 ms` warm full-frame vs `1,842 ms` tuned (`-24%`) |
| Thin-strip crop upscaling quirk | `780×110` crop with `det_limit_side_len=480` took `2,428–3,330 ms` | Calling detector on small wide crops triggers internal upscaling |
| Non-streaming REST TTS (`bulbul:v3`) | Real `[VISUAL X-RAY]` log with cache HIT (`ocr=21.9 ms`, `llm=501.5 ms`) | `tts=2,863.9 ms` = **75%** of total `3,815.5 ms` response |

## 2. Cold vs Warm Baseline Measurements (Actual Hardware)

| Configuration | Init Latency | Cold First Call | Warm Calls (3 runs) |
| :--- | :--- | :--- | :--- |
| Default `RapidOCR()` (960×540 synthetic UI) | `388.8 ms` | `3,897.4 ms` | `2,452.1`, `2,428.2`, `2,531.9 ms` |
| Tuned `RapidOCR(det_limit_side_len=480, use_cls=False)` | `436.6 ms` | `3,544.3 ms` | `1,842.4`, `1,877.1 ms` |
| Tier-0 Cache HIT (unchanged frame, live `m07_5_demo`) | `0 ms` | — | **`12.9–21.9 ms`** |

## 3. Live End-to-End `[VISUAL X-RAY]` Breakdown (Real Sarvam APIs)

| Run | Screen | `STT (saaras:v4)` | `OCR` | `LLM (sarvam-105b)` | `TTS (bulbul:v3)` | `TOTAL` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 (Cache HIT) | Antigravity IDE | `446.1 ms` | **`21.9 ms`** | `501.5 ms` | `2,863.9 ms` | **`3,815.5 ms`** |
| 2 (Cache MISS) | Browser / Claude | `692.0 ms` | `10,651.6 ms` | `692.8 ms` | `3,535.7 ms` | `15,321.2 ms` |
| 3 (Cache MISS) | Browser / Claude | `854.1 ms` | `5,798.5 ms` | `672.2 ms` | `2,964.3 ms` | `9,968.2 ms` |
| 4 (Cache MISS) | WhatsApp | `1,082.2 ms` | `3,695.2 ms` | `538.0 ms` | `2,489.5 ms` | `7,098.4 ms` |
| 5 (Cache MISS) | Windows Settings | `897.8 ms` | `5,366.4 ms` | `625.3 ms` | `2,673.7 ms` | `9,201.0 ms` |

## 4. Provider Evaluation Summary

| Library | Installed in `.venv` | CPU Windows Support | Status |
| :--- | :--- | :--- | :--- |
| `rapidocr-onnxruntime` | Yes (`1.4.4`) | Yes (ONNX Runtime CPU) | **Selected default** (zero extra install, reuse + tuning) |
| `opencv-python` (`cv2`) | Yes | Yes | Used for diffing, contours, Laplacian blur, Sobel text gate, scroll `phaseCorrelate` |
| `paddleocr` | No | Heavy install | Documented as optional future provider |
| `pytesseract` | No | Requires external binary | Optional baseline only |

## 5. Key Honest Limitation

Even after OCR drops to `~20 ms` on cache hits, **Sarvam `bulbul:v3` REST TTS still takes `2.5–3.5 s`**. Reaching true ~1.2–1.8 s live-call turn latency requires switching live audio synthesis to **Sarvam WebSocket streaming (`bulbul:v4-flash`)** on top of this Module 7.9 perception foundation.
