"""Summarize Phase 1 real desktop latency traces."""

from __future__ import annotations

import json
import statistics
from pathlib import Path


def percentile(values: list[float], p: float) -> float:
    values = sorted(values)
    if not values:
        raise ValueError("no values")
    if len(values) == 1:
        return values[0]
    rank = (len(values) - 1) * p
    lo, hi = int(rank), min(int(rank) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (rank - lo)


def main() -> None:
    root = Path("data/latency_traces")
    rows = []
    for path in sorted(root.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("record_type") == "event":
                rows.append(row)
    turns: dict[str, dict[str, dict]] = {}
    for row in rows:
        turns.setdefault(str(row.get("turn_id")), {})[str(row.get("event"))] = row
    metrics: dict[str, list[float]] = {}
    for events in turns.values():
        speech = events.get("speech_end", {})
        speech_perf = speech.get("client_perf_ms")
        playback = events.get("playback_start", {})
        playback_perf = playback.get("client_perf_ms")
        if isinstance(speech_perf, (int, float)) and isinstance(playback_perf, (int, float)):
            metrics.setdefault("speech_end_to_playback_start_ms", []).append(playback_perf - speech_perf)
        for name in ("final_transcript", "llm_first_token", "first_sentence", "tts_first_audio"):
            event = events.get(name, {})
            value = event.get("server_elapsed_ms")
            if isinstance(value, (int, float)):
                metrics.setdefault(name + "_from_request_ms", []).append(float(value))
    print(json.dumps({
        "turns_seen": len(turns),
        "complete_playback_turns": len(metrics.get("speech_end_to_playback_start_ms", [])),
        "metrics": {
            name: {
                "count": len(values),
                "p50_ms": round(statistics.median(values), 1),
                "p90_ms": round(percentile(values, 0.90), 1),
            }
            for name, values in metrics.items()
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
