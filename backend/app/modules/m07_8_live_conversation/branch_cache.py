"""Bounded, versioned speculative branch audio cache."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from backend.app.core.config import AppSettings
from backend.app.modules.m07_5_demo.sarvam_adapters import generate_sarvam_reasoning_response
from backend.app.modules.m07_5_demo.router import _synthesize_unified_tts


@dataclass(frozen=True)
class BranchAudio:
    label: str
    step_id: str
    language: str
    screen_hash: str
    text: str
    audio_base64: str
    mime: str


class BranchAudioCache:
    labels = ("YES", "NO", "ANNOTATE")

    def __init__(self) -> None:
        self._items: dict[tuple[str, str, str, str], BranchAudio] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def invalidate_session(self, session_id: str) -> None:
        self._items = {key: item for key, item in self._items.items() if key[0] != session_id}

    async def prepare(
        self,
        settings: AppSettings,
        session_id: str,
        step_ids: list[str],
        step_context: str,
        language: str,
        screen_hash: str,
    ) -> None:
        lock = self._locks.setdefault(session_id, asyncio.Lock())
        async with lock:
            for step_id in step_ids[:2]:
                for label in self.labels:
                    key = (session_id, step_id, language, screen_hash + ":" + label)
                    if key in self._items:
                        continue
                    text, _ = await generate_sarvam_reasoning_response(
                        settings,
                        "You are a concise tutor. Return one short spoken branch response.",
                        f"Step context: {step_context}\nBranch: {label}",
                        max_tokens=48,
                        timeout_seconds=8.0,
                    )
                    audio, _, _, mime, _, _ = await _synthesize_unified_tts(
                        settings, text, language_code=language
                    )
                    self._items[key] = BranchAudio(
                        label, step_id, language, screen_hash, text, audio, mime
                    )

    def get(self, session_id: str, step_id: str, language: str, screen_hash: str, label: str) -> BranchAudio | None:
        return self._items.get((session_id, step_id, language, screen_hash + ":" + label))


BRANCH_AUDIO_CACHE = BranchAudioCache()
