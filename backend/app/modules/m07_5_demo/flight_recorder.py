"""Opt-in, human-readable per-session tutor turn recorder."""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import threading
import time
import traceback
from pathlib import Path
from typing import Any

_lock = threading.RLock()
_turns: dict[str, dict[str, dict[str, Any]]] = {}
_started: dict[str, Any] = {}


def enabled() -> bool:
    return os.getenv("TUTOR_DIAG_TRACE", "").lower() == "true"


def _safe(value: Any) -> Any:
    if isinstance(value, BaseException):
        return {"error": str(value), "traceback": "".join(traceback.format_exception(value))}
    if isinstance(value, dict):
        return {k: (
            "[REDACTED]" if re.search(r"api.?key|secret|token|password|base64", str(k), re.I)
            or ("audio" in str(k).lower() and not str(k).lower().endswith(("_ms", "_mime")))
            else _safe(v)
        ) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    if isinstance(value, bytes):
        return f"[bytes {len(value)} omitted]"
    if isinstance(value, str):
        for key, secret in os.environ.items():
            if re.search(r"api.?key|secret|token|password", key, re.I) and len(secret) >= 8:
                value = value.replace(secret, "[REDACTED]")
        value = re.sub(r'(?i)(api[_-]?key|authorization|api-subscription-key)(["\s:=]+)([^\s"\n,}]+)', r'\1\2[REDACTED]', value)
        return value
    return value


def startup(settings: Any = None) -> None:
    if not enabled():
        return
    try:
        _startup_impl(settings)
    except Exception as exc:
        print(f"[FLIGHT RECORDER ERROR] startup {type(exc).__name__}: {exc}", flush=True)


def _startup_impl(settings: Any) -> None:
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=2).stdout.strip() or "unknown"
    except Exception:
        commit = "unknown"
    _started.update({
        "git_commit": commit,
        "flags": {k: os.getenv(k, default) for k, default in {
            "TUTOR_DIAG_TRACE": "false", "STREAMING_STT": "true", "PERSISTENT_TTS": "true",
            "PRISM_ROUTING": "false", "CACHED_BRANCHES": "false",
            "SPECULATIVE_LLM": "false", "LIVE_STREAMING_ENABLED": "true",
        }.items()},
        "models": {k: str(getattr(settings, k, "unknown")) for k in ("sarvam_text_model", "sarvam_tts_model", "sarvam_stt_model")},
    })
    root = Path("reports/flow")
    root.mkdir(parents=True, exist_ok=True)
    (root / "_startup.log").write_text(
        "TUTOR FLIGHT RECORDER STARTUP\n" + json.dumps(_safe(_started), ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def record(session: str, turn: str, event: str, *, source: str | None = None, at_ms: float | None = None, speech_end_wall_ms: float | None = None, **data: Any) -> None:
    if not enabled() or not session or not turn:
        return
    try:
        if source is None:
            caller = inspect.currentframe().f_back
            source = f"{Path(caller.f_code.co_filename).name}:{caller.f_code.co_name}" if caller else "unknown"
        _record_impl(session, turn, event, source=source, at_ms=at_ms, speech_end_wall_ms=speech_end_wall_ms, **data)
    except Exception as exc:
        print(f"[FLIGHT RECORDER ERROR] {type(exc).__name__}: {exc}", flush=True)


def _record_impl(session: str, turn: str, event: str, *, source: str | None, at_ms: float | None, speech_end_wall_ms: float | None, **data: Any) -> None:
    now = at_ms if at_ms is not None else time.time() * 1000
    if source is None:
        caller = inspect.currentframe().f_back
        source = f"{Path(caller.f_code.co_filename).name}:{caller.f_code.co_name}" if caller else "unknown"
    safe_session = re.sub(r"[^A-Za-z0-9_-]", "_", session)[:100]
    with _lock:
        turns = _turns.setdefault(safe_session, {})
        item = turns.setdefault(turn, {"speech_end_ms": None, "events": [], "created": now})
        if speech_end_wall_ms is not None:
            item["speech_end_ms"] = min(item["speech_end_ms"], speech_end_wall_ms) if item["speech_end_ms"] is not None else speech_end_wall_ms
        item["events"].append((now, _safe(event), _safe(source)[:240], _safe(data)))
        if event in {"llm_chunk", "stt_partial"}:
            return
        root = Path("reports/flow")
        root.mkdir(parents=True, exist_ok=True)
        lines = ["TUTOR FLIGHT RECORDER", json.dumps(_safe(_started), ensure_ascii=False, default=str), ""]
        for tid, turn_data in sorted(turns.items(), key=lambda pair: pair[1]["created"]):
            lines.append(f"===== TURN {tid} =====")
            origin = turn_data["speech_end_ms"]
            for ts, name, src, fields in sorted(turn_data["events"], key=lambda row: row[0]):
                delta = f"{ts - origin:+.1f} ms" if origin is not None else "not measured"
                lines.append(f"[{delta}] {src} | {name}")
                if fields:
                    lines.append(json.dumps(fields, ensure_ascii=False, indent=2, default=str))
            lines.append("")
        (root / f"{safe_session}.log").write_text("\n".join(lines), encoding="utf-8")
