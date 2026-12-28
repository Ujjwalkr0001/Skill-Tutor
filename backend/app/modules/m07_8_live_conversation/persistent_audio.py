"""Session-scoped Bulbul v4 Flash connection pool with reconnect and cancellation gates."""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from typing import Any

from backend.app.core.config import AppSettings
from backend.app.modules.m07_8_live_conversation.sarvam_streaming import (
    build_sarvam_tts_ws_config,
    bulbul_connection,
    synthesize_connected_phrase,
)


@dataclass
class _VoiceSlot:
    stack: Any = None
    ws: Any = None
    lock: asyncio.Lock | None = None
    configured: tuple[str, str] | None = None


class PersistentBulbulPool:
    def __init__(self) -> None:
        self._slots: dict[str, _VoiceSlot] = {}
        self._guard = asyncio.Lock()
        self._generations: dict[str, int] = {}

    def begin_turn(self, session_id: str) -> int:
        self._generations[session_id] = self._generations.get(session_id, 0) + 1
        return self._generations[session_id]

    def invalidate(self, session_id: str) -> None:
        self._generations[session_id] = self._generations.get(session_id, 0) + 1

    async def _slot(self, session_id: str) -> _VoiceSlot:
        async with self._guard:
            slot = self._slots.setdefault(session_id, _VoiceSlot())
            if slot.lock is None:
                slot.lock = asyncio.Lock()
            return slot

    async def _connect(self, settings: AppSettings, slot: _VoiceSlot) -> Any:
        from contextlib import AsyncExitStack

        stack = AsyncExitStack()
        ws = await stack.enter_async_context(bulbul_connection(settings))
        slot.stack = stack
        slot.ws = ws
        slot.configured = None
        return ws

    async def synthesize(
        self,
        session_id: str,
        settings: AppSettings,
        text: str,
        language_code: str,
        generation_id: int,
        current_generation: callable,
    ) -> tuple[str, float, float, str]:
        slot = await self._slot(session_id)
        assert slot.lock is not None
        async with slot.lock:
            if generation_id != current_generation():
                raise asyncio.CancelledError
            for attempt in range(2):
                try:
                    if slot.ws is None:
                        await self._connect(settings, slot)
                    key = (language_code, settings.sarvam_tts_speaker)
                    config = (
                        build_sarvam_tts_ws_config(
                            language_code, settings.sarvam_tts_speaker, pace=1.08
                        )
                        if slot.configured != key
                        else None
                    )
                    result = await asyncio.wait_for(
                        synthesize_connected_phrase(slot.ws, text, config),  # type: ignore[arg-type]
                        timeout=12.0,
                    )
                    slot.configured = key
                    if generation_id != current_generation():
                        raise asyncio.CancelledError
                    return result
                except asyncio.CancelledError:
                    raise
                except Exception:
                    await self.close_slot(session_id)
                    if attempt == 1:
                        raise
        raise RuntimeError("persistent TTS failed")

    async def close_slot(self, session_id: str) -> None:
        slot = self._slots.get(session_id)
        if slot is None:
            return
        if slot.stack is not None:
            with contextlib.suppress(Exception):
                await slot.stack.aclose()
        slot.stack = None
        slot.ws = None
        slot.configured = None

    async def close_all(self) -> None:
        for session_id in list(self._slots):
            await self.close_slot(session_id)


PERSISTENT_BULBUL = PersistentBulbulPool()
