"""Standalone live benchmark script for Sarvam Token Factory Gemma 4 (`gemma4`)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.providers.sarvam.gemma_vision_provider import SarvamGemmaVisionProvider


async def run_benchmark(image_path: Path) -> None:
    """
    Input:
        image_path (Path):
            Path to a local authorized screenshot file to benchmark against `gemma4`.

    Processing:
        1. Load application settings (`SARVAM_API_KEY`, never printed).
        2. Initialize reusable `SarvamGemmaVisionProvider`.
        3. Execute one end-of-utterance visual query and print latency + token usage.

    Output:
        None (prints measured telemetry cleanly).

    Edge Cases Considered:
        - Exits cleanly with an honest message when the image file is missing.
    """
    if not image_path.exists():
        print(f"Benchmark image not found: {image_path}")
        return
    settings = get_settings()
    provider = SarvamGemmaVisionProvider(settings=settings)
    try:
        res = await provider.answer_visual_question(
            image_bytes=image_path.read_bytes(),
            question="Identify the active application, tab, and next useful action.",
            language="hi-IN",
        )
        print(f"MODEL: {res.model_identifier} | LATENCY_MS: {res.latency_ms}")
        print(
            f"TOKENS: prompt={res.prompt_tokens}, completion={res.completion_tokens}, "
            f"total={res.total_tokens}"
        )
        print(f"APP: {res.app} | TAB: {res.active_tab}")
        print(f"INSTRUCTION: {res.spoken_instruction}")
    finally:
        await provider.close()


if __name__ == "__main__":
    asyncio.run(run_benchmark(Path("data/debug_frames/latest_sent_to_llm.jpg")))
