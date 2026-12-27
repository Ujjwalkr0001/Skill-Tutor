# Module 7.11 — Sarvam Token Factory & Gemma 4 API Verification

## Verified Official Capabilities (`docs.sarvam.ai`)

| Property | Verified Value |
| :--- | :--- |
| Provider | Sarvam AI Token Factory |
| Model ID | `gemma4` (Gemma 4 31B) |
| Endpoint | `POST https://api.sarvam.ai/v2/chat/completions` |
| Auth Header | `api-subscription-key: <SARVAM_API_KEY>` (same key already configured!) |
| Image Input | Inline Base64 data URI (`data:image/jpeg;base64,...` or `image/png`; external URLs unsupported) |
| Context Window | 262,144 tokens (256K) |
| Reasoning Mode | Answers directly by default (`reasoning_tokens: 0`) |

## Live Authenticated Smoke Test (Actual Result)

Tested directly against `data/debug_frames/latest_sent_to_llm.jpg` using the configured `SARVAM_API_KEY` (never logged):

- **HTTP Status:** `200`
- **Measured Latency:** **`1,151.3 ms`** (**~1.15 s** — vs **`7,590–12,633 ms`** for local `RapidOCR`!)
- **Token Usage:** `prompt_tokens=309`, `completion_tokens=64`, `total_tokens=373`, `reasoning_tokens=0`
- **Parsed JSON Output:**
  ```json
  {
    "app": "Visual Studio Code",
    "active_tab": "Terminal",
    "summary": "A coding environment showing multiple Python files, a terminal with API POST requests, and a floating overlay window titled 'HunarVerse AI LISTENING'."
  }
  ```

## Optional Windows Dependencies Check

- `httpx`: installed (`True`)
- `uiautomation`: not installed (`False`) — kept optional so core remains cross-platform/mobile-ready
- `pywin32` (`win32com`): not installed (`False`) — documented as optional future enhancement
