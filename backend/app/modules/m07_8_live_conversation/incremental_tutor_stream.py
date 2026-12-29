"""Module 26.6: Incremental Sarvam-105B SSE streaming & validated speakable-phrase parser.

Buffers structured header metadata (`REPLY_LANG`, `INTENT`, `ACTION`, `ASSESSMENT`,
`RATIONALE`, `NEXT`) until validated, then yields complete multilingual `SAY:` phrases
for immediate Bulbul v4 WebSocket synthesis without waiting for full generation.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any
from typing import Callable

import httpx
from pydantic import BaseModel, Field

_SARVAM_CHAT_URL = "https://api.sarvam.ai/v1/chat/completions"
_HEADER_PREFIXES = (
    "REPLY_LANG:",
    "STYLE:",
    "LOCK:",
    "INTENT:",
    "ACTION:",
    "ASSESSMENT:",
    "RATIONALE:",
    "CONCEPT:",
    "NEXT:",
    "SCREEN_RESULT:",
)
_SENT_END_RE = re.compile(r"([.!?।])(?:\s+|$)")
_STEP_RE = re.compile(
    r"STEP\s+\d+\s*\|\s*TARGET:\s*([^|]+)\|\s*SAY:\s*(.*)",
    re.IGNORECASE,
)


def _structured_candidate(raw_text: str) -> str:
    """Return the JSON portion of a model reply, tolerating markdown fences."""
    candidate = str(raw_text or "").lstrip()
    if candidate.startswith("```"):
        first_newline = candidate.find("\n")
        if first_newline < 0:
            return ""
        candidate = candidate[first_newline + 1 :].lstrip()
    return candidate


def looks_like_structured_reply(raw_text: str) -> bool:
    """Whether a reply has committed to the structured JSON format."""
    candidate = _structured_candidate(raw_text)
    if candidate:
        return candidate.startswith("{")
    return str(raw_text or "").lstrip().startswith("```")


def decode_structured_speech(raw_text: str, *, log_failure: bool = True) -> dict[str, Any] | None:
    """Decode only the structured speech object; never return raw JSON as speech."""
    if not looks_like_structured_reply(raw_text):
        return None
    candidate = _structured_candidate(raw_text)
    try:
        parsed, _end = json.JSONDecoder().raw_decode(candidate)
    except (TypeError, ValueError):
        if log_failure:
            print(
                f"[SPEECH JSON PARSE FAILURE] source=structured_reply chars={len(str(raw_text or ''))}",
                flush=True,
            )
        return None
    if not isinstance(parsed, dict) or not (
        "speech" in parsed or "target_ids" in parsed
    ):
        if log_failure:
            print(
                f"[SPEECH JSON PARSE FAILURE] source=structured_reply chars={len(str(raw_text or ''))}",
                flush=True,
            )
        return None
    return parsed


def contains_json_fragment(text: str) -> bool:
    """Reject control-field fragments before any caption or voice output."""
    candidate = str(text or "")
    return any(marker in candidate for marker in (
        '"needs_screen"', '"target_confident"', '"target_ids"', '{"speech"',
        '\\"needs_screen\\"', '\\"target_ids\\"',
    ))


class StreamPhraseEvent(BaseModel):
    """Single validated, speakable phrase ready for immediate TTS synthesis."""

    seq: int
    say_text: str
    target_ids: list[str] = Field(default_factory=list)
    needs_screen: bool = False
    target_confident: bool = False
    explicit_clear_target: bool = False
    reply_lang: str = "KEEP"
    reply_style: str = "KEEP"
    language_lock: str = "KEEP"
    intent: str = "UNKNOWN"
    action: str = "EXPLAIN_CONCEPT"
    assessment: str = "NOT_ASSESSED"
    next_mode: str = "WAIT_ANSWER"


class IncrementalTutorStreamParser:
    """Stateful line/phrase parser preventing raw metadata leakage during token streaming."""

    def __init__(self, on_event: Callable[[str, dict[str, Any]], None] | None = None) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize empty line buffer, parsed metadata dict, and phrase sequence counter.

        Output:
            None.

        Edge Cases Considered:
            - Safe against single-character token splits and CRLF line endings.
        """
        self._buf = ""
        self._meta: dict[str, str] = {
            "reply_lang": "KEEP",
            "reply_style": "KEEP",
            "language_lock": "KEEP",
            "intent": "UNKNOWN",
            "action": "EXPLAIN_CONCEPT",
            "assessment": "NOT_ASSESSED",
            "next_mode": "WAIT_ANSWER",
        }
        self._header_ready = False
        self._seq = 0
        self._step_targets: list[str] = []
        self._explicit_clear_target = False
        self._needs_screen = False
        self._target_confident = False
        self._say_accum = ""
        self.raw_text = ""
        self._on_event = on_event
        self._structured_buf: str | None = None
        self._structured_done = False
        self._structured_seen = False
        self._structured_remainder = ""
        self._emitted_norm: set[str] = set()
        self._emitted_words: set[str] = set()

    def _note(self, event: str, **fields: Any) -> None:
        if self._on_event is not None:
            self._on_event(event, fields)

    def _consume_structured(self, *, final: bool) -> list[StreamPhraseEvent]:
        if self._structured_buf is None:
            return []
        candidate = _structured_candidate(self._structured_buf)
        if not candidate:
            if final:
                self._note("parser_failure", reason="empty_structured_reply", chars=len(self._structured_buf))
                print(
                    f"[SPEECH JSON PARSE FAILURE] source=stream chars={len(self._structured_buf)}",
                    flush=True,
                )
                self._structured_buf = None
            return []
        try:
            parsed, _end = json.JSONDecoder().raw_decode(candidate)
        except (TypeError, ValueError):
            if not final:
                return []
            self._note("parser_failure", reason="invalid_or_truncated_json", chars=len(self._structured_buf))
            print(
                f"[SPEECH JSON PARSE FAILURE] source=stream chars={len(self._structured_buf)}",
                flush=True,
            )
            self._structured_buf = None
            return []
        if not isinstance(parsed, dict) or not (
            "speech" in parsed or "target_ids" in parsed
        ):
            self._note("parser_failure", reason="missing_speech_fields", chars=len(self._structured_buf))
            print(
                f"[SPEECH JSON PARSE FAILURE] source=stream chars={len(self._structured_buf)}",
                flush=True,
            )
            self._structured_buf = None
            return []
        self._structured_done = True
        self._structured_seen = True
        self._structured_remainder = candidate[_end:]
        self._structured_buf = None
        self._header_ready = True
        self._needs_screen = bool(parsed.get("needs_screen", bool(parsed.get("target_ids"))))
        self._target_confident = bool(parsed.get("target_confident", False))
        raw_targets = parsed.get("target_ids")
        self._step_targets = (
            [str(item).strip().upper() for item in raw_targets if str(item).strip()]
            if isinstance(raw_targets, list)
            else []
        )
        self._explicit_clear_target = not bool(self._step_targets)
        event = self._emit_phrase(str(parsed.get("speech") or ""))
        self._note("parser_fields", speech=parsed.get("speech"), needs_screen=self._needs_screen, target_confident=self._target_confident, target_ids=self._step_targets)
        return [event] if event is not None else []

    def _parse_header_line(self, line: str) -> bool:
        """
        Input:
            line (str): Complete newline-terminated line.

        Processing:
            1. Parse `REPLY_LANG`, `INTENT`, `ACTION`, `ASSESSMENT`, `RATIONALE`, or `NEXT`.

        Output:
            bool: `True` if line was consumed as metadata header; `False` otherwise.

        Edge Cases Considered:
            - Marks `_header_ready` as soon as `REPLY_LANG` or any step header is seen.
        """
        clean = line.strip()
        up = clean.upper()
        if up.startswith("REPLY_LANG:"):
            for part in clean.split("|"):
                p = part.strip()
                pup = p.upper()
                if pup.startswith("REPLY_LANG:"):
                    val = p.split(":", 1)[1].strip()
                    self._meta["reply_lang"] = "KEEP" if val.upper() == "KEEP" else val
                elif pup.startswith("STYLE:"):
                    self._meta["reply_style"] = p.split(":", 1)[1].strip().lower() or "KEEP"
                elif pup.startswith("LOCK:"):
                    self._meta["language_lock"] = p.split(":", 1)[1].strip().upper() or "KEEP"
            self._header_ready = True
            return True
        if up.startswith("STYLE:"):
            self._meta["reply_style"] = clean.split(":", 1)[1].strip().lower() or "KEEP"
            return True
        if up.startswith("LOCK:"):
            self._meta["language_lock"] = clean.split(":", 1)[1].strip().upper() or "KEEP"
            return True
        if up.startswith(("INTENT:", "ACTION:", "ASSESSMENT:", "NEXT:", "RATIONALE:", "CONCEPT:", "SCREEN_RESULT:")):
            fields = re.split(
                r"\s*\|\s*(?=(?:INTENT|ACTION|ASSESSMENT|NEXT|RATIONALE|CONCEPT|SCREEN_RESULT):)",
                clean,
                flags=re.I,
            )
            if len(fields) > 1:
                for field in fields:
                    self._parse_header_line(field)
                return True
        if up.startswith("CONCEPT:"):
            return True
        if up.startswith("INTENT:"):
            self._meta["intent"] = clean.split(":", 1)[1].strip().upper() or "UNKNOWN"
            return True
        if up.startswith("ACTION:"):
            self._meta["action"] = clean.split(":", 1)[1].strip().upper() or "EXPLAIN_CONCEPT"
            return True
        if up.startswith("ASSESSMENT:"):
            self._meta["assessment"] = clean.split(":", 1)[1].strip().upper() or "NOT_ASSESSED"
            return True
        if up.startswith("RATIONALE:"):
            return True
        if up.startswith("SCREEN_RESULT:"):
            return True
        if up.startswith("NEXT:"):
            self._meta["next_mode"] = clean.split(":", 1)[1].strip().upper() or "WAIT_ANSWER"
            return True
        return False

    def _emit_phrase(self, text: str) -> StreamPhraseEvent | None:
        """
        Input:
            text (str): Complete speakable sentence extracted from `SAY:`.

        Processing:
            1. Strip stray metadata tags and skip blank strings.
            2. Construct ordered `StreamPhraseEvent` carrying current validated metadata.

        Output:
            StreamPhraseEvent | None: Validated phrase event, or `None` if blank.

        Edge Cases Considered:
            - Refuses to emit text containing raw `REPLY_LANG:`/`TARGET:`/`STEP ` tags.
        """
        clean = " ".join(text.split()).strip()
        if not clean:
            return None
        up = clean.upper()
        if any(up.startswith(pref) for pref in _HEADER_PREFIXES) or up.startswith("TARGET:"):
            return None
        import unicodedata as _ud
        norm_key = " ".join(_ud.normalize("NFKC", clean).casefold().split())
        words = {w for w in re.findall(r"\w+", norm_key) if len(w) >= 3}
        if norm_key in self._emitted_norm or (
            len(words) >= 4
            and self._emitted_words
            and len(words & self._emitted_words) / len(words) >= 0.70
        ):
            self._note("duplicate_phrase_suppressed", speech=clean)
            return None
        self._emitted_norm.add(norm_key)
        self._emitted_words.update(words)
        self._seq += 1
        return StreamPhraseEvent(
            seq=self._seq,
            say_text=clean,
            target_ids=list(self._step_targets),
            needs_screen=self._needs_screen,
            target_confident=self._target_confident,
            explicit_clear_target=self._explicit_clear_target,
            reply_lang=self._meta["reply_lang"],
            reply_style=self._meta["reply_style"],
            language_lock=self._meta["language_lock"],
            intent=self._meta["intent"],
            action=self._meta["action"],
            assessment=self._meta["assessment"],
            next_mode=self._meta["next_mode"],
        )

    def feed(self, delta: str) -> list[StreamPhraseEvent]:
        """
        Input:
            delta (str): Incremental text token delta from Sarvam SSE stream.

        Processing:
            1. Accumulate delta into `_buf` and process complete lines.
            2. Buffer metadata lines silently without emitting speech.
            3. On `STEP ... | TARGET: ... | SAY: ...`, emit complete sentences immediately.

        Output:
            list[StreamPhraseEvent]: Zero or more validated speakable phrase events.

        Edge Cases Considered:
            - Handles multilingual sentence terminators (`.`, `!`, `?`, Hindi `।`).
        """
        if not delta:
            return []
        self.raw_text += delta
        return self._process_delta(delta)

    def _process_delta(self, delta: str) -> list[StreamPhraseEvent]:
        """Consume buffered tokens without copying them into the raw response twice."""
        if self._structured_buf is not None:
            self._structured_buf += delta
            out = self._consume_structured(final=False)
            if self._structured_remainder:
                remainder, self._structured_remainder = self._structured_remainder, ""
                out.extend(self._process_delta(remainder))
            return out
        self._buf += delta
        out: list[StreamPhraseEvent] = []

        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.rstrip("\r")
            if not line.strip():
                continue
            if line.strip().startswith("```"):
                continue
            if looks_like_structured_reply(line):
                self._structured_done = False
                self._structured_buf = line
                out.extend(self._consume_structured(final=True))
                if self._structured_remainder:
                    remainder, self._structured_remainder = self._structured_remainder, ""
                    out.extend(self._process_delta(remainder))
                continue
            if self._structured_seen:
                self._note("parser_failure", reason="non_json_after_structured_reply", chars=len(line))
                continue
            if self._parse_header_line(line):
                continue
            m = _STEP_RE.match(line.strip())
            if m:
                self._header_ready = True
                raw_tgt = m.group(1).strip()
                self._explicit_clear_target = raw_tgt.upper() == "NONE"
                self._step_targets = (
                    []
                    if self._explicit_clear_target
                    else [t.strip() for t in raw_tgt.split(",") if t.strip()]
                )
                say_part = m.group(2).strip()
                ev = self._emit_phrase(say_part)
                if ev is not None:
                    out.append(ev)
                continue
            if self._header_ready and not line.strip().upper().startswith("STEP "):
                self._say_accum = f"{self._say_accum} {line.strip()}".strip()
                while True:
                    sm = _SENT_END_RE.search(self._say_accum)
                    if not sm:
                        break
                    end_pos = sm.end(1)
                    phrase = self._say_accum[:end_pos]
                    self._say_accum = self._say_accum[sm.end() :].lstrip()
                    ev = self._emit_phrase(phrase)
                    if ev is not None:
                        out.append(ev)
            elif not self._header_ready:
                self._say_accum = f"{self._say_accum} {line.strip()}".strip()
                while True:
                    sm = _SENT_END_RE.search(self._say_accum)
                    if not sm:
                        break
                    end_pos = sm.end(1)
                    phrase = self._say_accum[:end_pos]
                    self._say_accum = self._say_accum[sm.end() :].lstrip()
                    ev = self._emit_phrase(phrase)
                    if ev is not None:
                        out.append(ev)
        if self._structured_buf is None:
            if looks_like_structured_reply(self._buf):
                self._structured_done = False
                self._structured_buf = self._buf
                self._buf = ""
                out.extend(self._consume_structured(final=False))
                if self._structured_remainder:
                    remainder, self._structured_remainder = self._structured_remainder, ""
                    out.extend(self._process_delta(remainder))
        return out

    def flush(self) -> list[StreamPhraseEvent]:
        """
        Input:
            None.

        Processing:
            1. Flush remaining buffered line or trailing `SAY:` sentence at end-of-stream.

        Output:
            list[StreamPhraseEvent]: Any final validated phrase events.

        Edge Cases Considered:
            - Safely ignores trailing metadata-only lines.
        """
        out: list[StreamPhraseEvent] = []
        if self._structured_buf is None and looks_like_structured_reply(self._buf):
            self._structured_done = False
            self._structured_buf = self._buf
            self._buf = ""
        if self._structured_buf is not None:
            out.extend(self._consume_structured(final=True))
            if self._structured_remainder:
                remainder, self._structured_remainder = self._structured_remainder, ""
                out.extend(self._process_delta(remainder))
                out.extend(self.flush())
            return out
        tail = self._buf.strip()
        self._buf = ""
        if self._structured_seen and tail and not looks_like_structured_reply(tail):
            self._note("parser_failure", reason="non_json_tail_after_structured_reply", chars=len(tail))
            return out
        structured_tail = None
        if tail:
            try:
                structured_tail = json.loads(tail)
            except (TypeError, ValueError):
                structured_tail = None
        if isinstance(structured_tail, dict) and (
            "speech" in structured_tail or "target_ids" in structured_tail
        ):
            self._needs_screen = bool(
                structured_tail.get("needs_screen", bool(structured_tail.get("target_ids")))
            )
            self._target_confident = bool(structured_tail.get("target_confident", False))
            raw_targets = structured_tail.get("target_ids")
            self._step_targets = (
                [str(item).strip().upper() for item in raw_targets if str(item).strip()]
                if isinstance(raw_targets, list)
                else []
            )
            self._explicit_clear_target = not bool(self._step_targets)
            ev = self._emit_phrase(str(structured_tail.get("speech") or ""))
            if ev is not None:
                out.append(ev)
        elif tail and not self._parse_header_line(tail):
            m = _STEP_RE.match(tail)
            if m:
                raw_tgt = m.group(1).strip()
                self._explicit_clear_target = raw_tgt.upper() == "NONE"
                self._step_targets = (
                    []
                    if self._explicit_clear_target
                    else [t.strip() for t in raw_tgt.split(",") if t.strip()]
                )
                ev = self._emit_phrase(m.group(2).strip())
                if ev is not None:
                    out.append(ev)
            elif self._header_ready:
                self._say_accum = f"{self._say_accum} {tail}".strip()
            else:
                self._say_accum = f"{self._say_accum} {tail}".strip()
        if self._say_accum.strip():
            ev = self._emit_phrase(self._say_accum)
            self._say_accum = ""
            if ev is not None:
                out.append(ev)
        return out


async def stream_sarvam_105b_sse(
    settings: Any,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 340,
    timeout_seconds: float = 12.0,
) -> AsyncIterator[str]:
    """
    Input:
        settings (AppSettings): Application settings containing `sarvam_api_key`.
        system_prompt (str): Tutor system instructions.
        user_prompt (str): Context-enriched learner prompt.
        max_tokens (int): Maximum completion token budget.
        timeout_seconds (float): HTTP stream timeout in seconds.

    Processing:
        1. Open SSE stream against `https://api.sarvam.ai/v1/chat/completions` (`stream=True`).
        2. Yield each non-empty `choices[0].delta.content` string delta as it arrives.

    Output:
        AsyncIterator[str]: Incremental text deltas.

    Edge Cases Considered:
        - Terminates cleanly on `[DONE]` or caller cancellation (`aclose()`).
        - Raises HTTP error on non-200 status for caller non-streaming fallback.
    """
    api_key = settings.sarvam_api_key.get_secret_value().strip()
    body = {
        "model": settings.sarvam_text_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": max_tokens,
        "stream": True,
    }
    async with (
        httpx.AsyncClient(timeout=timeout_seconds) as client,
        client.stream(
            "POST",
            _SARVAM_CHAT_URL,
            headers={"api-subscription-key": api_key},
            json=body,
        ) as resp,
    ):
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            payload = line[6:].strip()
            if payload == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
                tok = ((chunk.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                if tok:
                    yield tok
            except json.JSONDecodeError:
                continue
