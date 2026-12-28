# Live latency and annotation investigation

Date: 2026-12-28<br>
Scope: investigation only. No routing, timing, model, or target-selection behavior was changed. The only code changes are opt-in trace logging in `desktop-companion/overlay.js` and `backend/app/modules/m07_5_demo/router.py`.

## 1. Runtime status

The runtime values below were obtained from `AppSettings` and the source-controlled defaults. The current shell had no flag overrides. `SARVAM_API_KEY` is configured; its value is not logged.

| Capability | Configured value | Effective runtime value in the current shell | Does the desktop live path call it? | Evidence |
|---|---|---|---|---|
| Saaras STT model | `saaras:v4` | `saaras:v4` | Yes, first through the browser/Electron WebSocket | `overlay.js` opens `/ws/demo/stt/{session_id}`; backend connects to `speech-to-text-realtime/ws?model=saaras:v4` |
| STT `stream_type` | `fast` | `fast` | Yes on the WebSocket path | Hard-coded in the upstream WebSocket URL in `m07_5_demo/router.py` |
| STT REST fallback | `saaras:v4` | Available | Yes when no final WS transcript is available within the 800 ms client wait, or when the WS becomes unavailable | `handleQuestion()` sends the audio; `ask-live-stream` calls `transcribe_learner_audio()` when `precomputed_transcript` is absent |
| LLM | `sarvam-105b-conversations` | `sarvam-105b-conversations` | Yes | `stream_sarvam_105b_sse()` sends `stream: true`; `AppSettings.sarvam_text_model` is the model field |
| Persistent Bulbul | `PERSISTENT_TTS=true` by default | `true` by default; no shell override | Yes only on the SSE stream path | `PERSISTENT_BULBUL.synthesize()` is called when `PERSISTENT_TTS` is enabled |
| Bulbul model | `bulbul:v4-flash` | `bulbul:v4-flash` | Yes on the WS path | `bulbul_connection()` uses `settings.sarvam_tts_model`; unified fallback uses the same configured model after WS retry failure |
| Prism routing | `PRISM_ROUTING=false` by default | `false` | No in the normal current runtime | The call is guarded in `ask-live-stream`; when enabled it runs only after all phrases have been synthesized |
| Cached branch audio | `CACHED_BRANCHES=false` by default | `false` | No | The prepare call is flag-gated. There is no `BRANCH_AUDIO_CACHE.get()` call in the live reply path, so even an enabled cache is scheduled but not consumed here |
| Speculative LLM | `SPECULATIVE_LLM=false` by default | `false` | No | `overlay.js` gates `/api/v1/demo/speculative` on this flag |
| Screen prefetch | No separate flag; active in the desktop flow | Active after 350 ms of speech | Yes, background | `overlay.js` captures `speech_start` and posts `/api/v1/demo/prefetch-screen`; backend runs Gemma snapshot and WinOCR concurrently |
| Retrieval | No separate flag; remote retrieval is query-gated | Background on `/ask-live-stream`; awaited on `/ask-live` fallback | Yes, but differently per route | SSE creates `retrieval_task` and never awaits or injects its result. The non-stream fallback awaits `_retrieve_live_ctx()` on the critical path |

### Silent or weakly visible fallbacks

1. STT WebSocket failure is mostly silent in the desktop client. `socket.onerror` only sets `state.sttEnabled = false`; it does not print the error. Fatal server events also only disable the socket. The REST fallback then happens later through the HTTP live endpoint.

2. SSE failure or a non-OK response switches to `/api/v1/demo/ask-live` if zero phrases were delivered. The client logs `[STREAM FALLBACK -> ask-live]`, but a non-OK response does not include the HTTP status in that log.

3. Persistent Bulbul failure is swallowed in `_build_phrase_event()`:

   ```python
   except Exception:
       reuse_voice = True
   ```

   With persistent mode enabled, `open_voice` is normally `None`, so this does not establish a usable per-turn fallback connection. The subsequent fallback condition can leave no valid audio variables. There is no error reason in that branch.

4. `_synthesize_unified_tts()` retries the Bulbul WebSocket once, then falls back to REST. Those branches do log `[TTS RETRY]` and `[TTS FALLBACK]`. Each failed WebSocket attempt can consume the 12-second synthesis timeout before REST is reached.

5. Prefetch exceptions are logged as `[PREFETCH] ... ERROR`, but the streaming reply does not perform fresh vision when prefetch is absent or stale. It uses the cached tuple/default snapshot in the SSE path.

6. Background retrieval has no consumer. If the task raises, its exception is not converted to a reply fallback. The newly added trace records successful completion only.

7. Speculative requests swallow all client exceptions in `catch { /* candidate is disposable */ }`; there is no runtime reason log. This path is disabled by default.

## 2. Why the live path reaches 12–15 seconds

The strongest code-and-log evidence is that the desktop stream is falling back to the non-stream route for at least some turns, or that the stream's TTS path is failing/retrying.

The existing `data/diag_traces/*.jsonl` contains 32 real turns. Those rows have populated retrieval statuses such as `LIVE_VECTOR_ONLY`, `LIVE_GRAPHRAG`, and `CACHED_OBJECTIVE_HIT`. The current SSE route leaves `_live_bundle` as `None` and never awaits its background retrieval task, so those populated retrieval-status rows identify the non-stream `/api/v1/demo/ask-live` path, not a clean SSE turn.

The historical diagnostic rows measured:

| Historical field | Turns | p50 (ms) | p90 (ms) | Meaning / limitation |
|---|---:|---:|---:|---|
| STT | 32 | 1,420.6 | 2,301.1 | Existing server diagnostic value; mixes reused WS transcripts and REST fallback |
| LLM first token | 32 | 1,181.6 | 3,117.4 | Existing diagnostic value |
| First validated phrase | 32 | 1,459.7 | 3,428.9 | Existing diagnostic value |
| Server `first_audio_byte` field | 32 | 2,736.9 | 6,792.1 | Not a browser playback measurement; route records after synthesized audio is returned |
| Total server turn | 32 | 11,904.4 | 19,452.7 | Existing diagnostic value; includes non-stream/fallback behavior |
| Retrieval | 0 | not measured | not measured | The diagnostic rows did not carry a retrieval duration |

Top three evidenced causes:

1. **Non-stream fallback / critical-path work.** The client falls back to `/ask-live` when SSE does not produce a phrase. `/ask-live` awaits retrieval, fresh perception, a complete 105B response, and unified TTS before returning. The historical totals of 11.9 s p50 and 19.5 s p90 match this serialized shape. The exact fallback percentage is not measured in the existing traces.

2. **STT fallback or late final transcript.** The client waits at most 800 ms for the realtime final. Historical STT values reach 4,504.2 ms in one row and p90 2,301.1 ms across the 32 rows. The current logs do not distinguish every WS final from every REST fallback, so the per-turn transport split is not measured.

3. **TTS buffering/retry.** The server does not forward the first Bulbul audio frame to Electron. `synthesize_connected_phrase()` collects audio until the provider completion event, then the phrase is sent to the browser. On errors, the unified path performs a retry and then REST fallback. The existing `first_audio_byte` p90 is 6,792.1 ms, but this is server-side audio availability, not actual first audible playback.

## 3. Fresh 10-turn measurement status

The requested new 10-turn interactive run has not happened in this session. Therefore no values are invented:

| Turn | Speech end | Endpointing | Final transcript | Retrieval | Screen capture | OCR | Vision | Prism | LLM first token | First sentence | TTS connect | TTS first audio | Playback start | Blocked reply |
|---:|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 2 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 3 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 4 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 5 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 6 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 7 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 8 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 9 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |
| 10 | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured | not measured |

The new trace fields are now emitted to `data/latency_traces/<session_id>.jsonl`. With `TUTOR_DIAG_TRACE=true`, per-turn `start.jpg` and `end.jpg` frames are saved under `data/annotation_traces/<hashed-session>/<hashed-turn>_{start,end}.jpg`.

## 4. Wrong-highlight investigation

The current repository has historical annotation traces, but it does not have five per-turn captured frames. `data/debug_frames/latest_sent_to_llm.jpg` is a single overwritten last frame, not a five-case archive. Exact final pixel positions are also not logged; the overlay converts normalized coordinates using the annotation window's current `window.innerWidth` and `window.innerHeight`.

The following five bad historical cases are therefore evidence from logs, with frame and final pixel position marked unavailable:

| Case | User text | IDs selected by LLM | Elements/boxes returned and drawn | Frame / pixel position |
|---|---|---|---|---|
| `ts_045d819fdd7a`, turn 6 | `I want you to annotate my screen.` | `B7,B8,B9,B67,B89` and later `B89` | `File Home` `[.0146,.0676,.0677,.0796]`; `Home` `[.0438,.0685,.0677,.0796]`; `Insert` `[.0792,.0685,.1010,.0796]`; `Slides` `[.1146,.1898,.1323,.1991]`; `Slide 1 of 1 English...` `[.0078,.9278,.1182,.9398]` | Frame unavailable; pixel position not logged |
| `ts_0fa13876226c`, turn 2 | `Lights kaise add hoti hain?` | `B12,B13`, `B9,B10`, `B7,B8` | `Animations` `[.2349,.0676,.2797,.0796]`; `Animations Record` `[.2349,.0676,.3719,.0796]`; `Design` `[.1495,.0444,.1734,.0565]`; `Design Transitions` `[.1495,.0444,.2255,.0565]`; `Home` `[.0484,.0454,.0693,.0546]`; `Insert` `[.0844,.0454,.1052,.0546]` | Frame unavailable; this is an over-broad tab set, not a single target |
| `ts_1b6582d1b787`, turn 4 | `Maine galat text bhar diya, isko hataun kaise?` | `B51,B46`, then `B51` | Final badges were `Paste` `[.0182,.1435,.0354,.1537]`, `Shape` `[.7917,.1333,.8130,.1463]`, and `Paste` again. The spoken text told the learner to use `B51`/`B46`. | Frame unavailable; exact target-to-box mapping is inconsistent with the spoken target |
| `ts_5cde0f33b056`, turn 3 | `Kya dikh raha hai meri screen mein tumhein?` | `B148,B153`, `B189,B192`, then `NONE` | `Teaching` `[.1479,.6167,.1776,.6287]`; `Truth)` `[.2651,.6167,.2854,.6278]`; `(Relative,` `[.2615,.7009,.2859,.7111]`; garbled OCR text `[.3323,.7148,.3854,.7278]` | Frame unavailable; evidence points to the tutor's own window and word fragments |
| `ts_1b6582d1b787`, turn 5 | `Yeah.` | `NONE`, then `B73,B76` | `TITLE BY ME` `[.0625,.2741,.0969,.2824]` and `2` `[.0083,.3648,.0125,.3769]` despite the first step explicitly selecting no target | Frame unavailable; exact pixel position not logged |

### Root causes for wrong highlights

1. **HunarVerse self-capture is real.** `desktopCapturer` excludes source names containing `hunarverse`, but selecting an entire screen still includes the browser Checkpoint 3 window and annotation overlay. `overlay_rect` filters only the floating overlay rectangle. It does not exclude the Checkpoint 3 browser window or other HunarVerse windows. Historical prompt evidence includes `APP: HunaVerse Annotation Overlay`, `127.0.0.1:8000/checkpoint3`, `Check my step`, `Settings & Preparation Details`, and the entire lesson panel as OCR elements.

2. **The SSE path can use stale prefetch.** It calculates `_has_complete_prefetch(...)` and logs a bypass reason, but then reads `_PREFETCH_CACHE` unconditionally. `pf_ok` is not used to reject the cache. A screen change during or after speech can therefore leave the LLM with the previous frame's element table.

3. **OCR IDs are word-level, not semantic controls.** `build_indexed_word_boxes()` assigns `B<n>` to individual words and line boxes. Although `control_type`, `region`, and `parent` fields exist, WinOCR does not populate them, so most entries sent to the LLM have `unknown` values. The logs show selections such as `Teaching`, `Truth)`, `(Relative,`, and single fragments rather than a complete control.

4. **DPI and monitor geometry are not carried through the live path.** Electron captures a selected source using a thumbnail sized from the primary display, while the annotation window is created on the primary display. The normalized box is drawn as `normalized_box * window.innerWidth/innerHeight`. No source monitor origin, source dimensions, DPI scale, or multi-monitor offset is sent with the frame. The supplied `overlay_rect` only describes HunarVerse's overlay, not capture geometry.

5. **Box snapping is not the main selector in the SSE path.** The SSE `_build_anns()` maps selected IDs directly to the cached `id_map` and validates the existing box. It does not call `snap_label_to_exact_box()` to choose another element. The non-stream path also resolves selected IDs directly from the current `id_map`. The evidence therefore points first to wrong/stale IDs and capture geometry, not box_snapper switching an ID to a similar label.

6. **Highlights are drawn without a user request in several routes.** `speakStepInstruction()` calls `annotateCurrentLessonStep(sess)` automatically when an instruction is spoken. The stream renderer also displays every `phrase.annotations` payload. There is no user-consent gate for an instruction-time annotation; `highlightsHidden` is only a local hide toggle.

## 5. Why tutor instructions appear in the UI

There is no separate internal-instruction field and learner-facing spoken field in the session snapshot.

The backend returns:

```python
"current_instruction": sess.last_instruction or cur.instruction
```

Then both frontends display it directly:

- `checkpoint3.html` writes `s.current_instruction` into the console instruction and tutor chat.
- `overlay.js::renderLessonBanner()` writes `sess.current_instruction` into `instructionText`.
- `overlay.js::speakStepInstruction()` sends that same field to `/api/v1/demo/speak`.

Therefore a step-generation instruction intended as tutor control/context is simultaneously rendered, spoken, and placed in the UI. This is a field-separation problem, not a TTS problem.

## 6. Why cell referencing appears under “basic spreadsheet operations”

The curriculum metadata in the existing trace contains separate competencies and lessons, including `basic spreadsheet operations` and `cell referencing`. However, the active session is `les_1_1_s1` under the lesson title `basic spreadsheet operations`, while the generated current objective is `Relative, Absolute, Mixed` cell references.

The cause is in lesson compilation:

1. `compile_lesson_context()` selects the lesson by `lesson_id`.
2. `generate_teaching_steps_llm()` sends the lesson title/objective plus up to 900 characters of educational context to the LLM.
3. The returned JSON steps are accepted without checking that each objective remains within the selected lesson's competency.
4. The generated steps are then attached to the selected lesson unchanged.

The educational context contains cell-reference material, so the step generator can select that concept even though the selected lesson title is broader. This is evidenced by the trace: `lesson_title=basic spreadsheet operations`, `step_id=les_1_1_s1`, and objective `Relative, Absolute, Mixed`.

## 7. Trace commands for the required 10-turn run

Run the backend in one PowerShell window:

```powershell
Set-Location "C:\Users\sahai\Desktop\GenAI proj\HunarVerse AI"
$env:PYTHONPATH="."
$env:TUTOR_DIAG_TRACE="true"
$env:LIVE_STREAMING_ENABLED="true"
$env:PERSISTENT_TTS="true"
$env:STREAMING_STT="true"
$env:PRISM_ROUTING="false"
$env:CACHED_BRANCHES="false"
$env:SPECULATIVE_LLM="false"
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Run Electron in a second PowerShell window with the same flags:

```powershell
Set-Location "C:\Users\sahai\Desktop\GenAI proj\HunarVerse AI"
$env:TUTOR_DIAG_TRACE="true"
$env:LIVE_STREAMING_ENABLED="true"
$env:PERSISTENT_TTS="true"
$env:STREAMING_STT="true"
$env:PRISM_ROUTING="false"
$env:CACHED_BRANCHES="false"
$env:SPECULATIVE_LLM="false"
Set-Location .\desktop-companion
npm start
```

Speak ten turns in the desktop app. Afterward, inspect the traces:

```powershell
Set-Location "C:\Users\sahai\Desktop\GenAI proj\HunarVerse AI"
$env:PYTHONPATH="."
.\.venv\Scripts\python.exe scripts\summarize_latency.py
Get-ChildItem data\latency_traces -File | Sort-Object LastWriteTime
Get-ChildItem data\diag_traces -File | Sort-Object LastWriteTime
Get-ChildItem data\annotation_traces -Recurse -File | Sort-Object LastWriteTime
```

The requested 10-turn p50/p90 and blocked-stage table must be calculated from that fresh run. Until those turns occur, those values remain `not measured` as shown above.

## 8. Proposed fixes, in priority order

1. **P0 — make the live route choice observable and stop hiding fallback reasons.** Log the SSE HTTP status/error, STT WebSocket close/error reason, actual route (`ask-live-stream` or `ask-live`), and TTS path (`persistent WS`, `fresh WS`, or REST) under one turn ID.

2. **P0 — fix the stale-cache decision.** In the streaming path, use the `pf_ok` result to reject stale/missing prefetch instead of using `_PREFETCH_CACHE` unconditionally. This should be measured before any visual-model change.

3. **P0 — make capture geometry explicit.** Send source width/height, display ID, display origin, scale factor, and selected-source type with each frame; draw annotations against the matching source geometry rather than always the primary display window.

4. **P1 — exclude all HunarVerse windows from full-screen evidence.** The current overlay rectangle is insufficient. Either capture the selected external window or maintain exclusion regions for every HunarVerse window visible in the selected screen.

5. **P1 — separate semantic element selection from word OCR.** Send grouped elements with reliable region/control/parent metadata, and preserve the invariant that box snapping may refine only the already-selected element.

6. **P1 — stream actual first Bulbul audio or redefine the metric.** The current server waits for the completion event before sending a phrase. Also repair the persistent-pool exception branch so it logs and uses a real fallback.

7. **P2 — separate internal step instructions from learner-facing speech/UI.** Add distinct fields for tutor control context, visible instruction, and spoken text.

8. **P2 — validate generated steps against the selected lesson competency.** Reject or regenerate a step whose objective is outside the selected lesson instead of accepting educational-context drift.

Tests run after adding diagnostics: `node --check desktop-companion/overlay.js` passed; focused streaming/retrieval tests passed (`12 passed`).
