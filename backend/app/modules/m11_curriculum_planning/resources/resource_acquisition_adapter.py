"""Authorized resource content acquisition adapter connecting M10 candidates to M03/M04."""

from __future__ import annotations

import hashlib
import re

import httpx
from backend.app.modules.m10_resource_discovery.resource_filter import _is_unsafe_url
from backend.app.modules.m10_resource_discovery.schemas import ResourceCandidate
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.schemas import AcquisitionState


def _strip_html_to_text(html: str) -> str:
    """
    Input:
        html (str): Raw HTML document text.

    Processing:
        1. Remove `<script>` and `<style>` blocks, strip remaining tags, collapse whitespace.

    Output:
        str: Clean readable plain text extracted from HTML.

    Edge Cases Considered:
        - Caps extracted text length safely to avoid unbounded memory growth.
    """
    no_scripts = re.sub(
        r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.IGNORECASE | re.DOTALL
    )
    text = re.sub(r"<[^>]+>", " ", no_scripts)
    return " ".join(text.split())[:20_000]


async def acquire_authorized_content(
    candidate: ResourceCandidate,
    config: CurriculumPlanningConfig,
) -> tuple[AcquisitionState, str | None, str | None, list[str]]:
    """
    Input:
        candidate (ResourceCandidate): Eligible resource candidate from Module 10.
        config (CurriculumPlanningConfig): Timeout and max byte limits.

    Processing:
        1. Reuse pre-ingested content if already present in `candidate.metadata`.
        2. Enforce SSRF safety check before any HTTP fetch.
        3. Never bypass YouTube download restrictions — mark YouTube URLs `METADATA_ONLY`.
        4. Fetch public web/text/HTML resources safely within byte & timeout limits.
        5. Generate deterministic `artifact_id` from canonical URL hash when content acquired.

    Output:
        tuple[AcquisitionState, str | None, str | None, list[str]]:
            `(acquisition_state, artifact_id, extracted_text, limitations)`.

    Edge Cases Considered:
        - Returns `ACQUISITION_BLOCKED` on unsafe URLs or disallowed domains.
        - Returns `METADATA_ONLY` for YouTube video pages without authorized media/transcripts.
        - Returns `ACQUISITION_FAILED` gracefully on HTTP errors or timeouts.
    """
    existing_text = candidate.metadata.get("ingested_content")
    if isinstance(existing_text, str) and existing_text.strip():
        art_id = str(
            candidate.metadata.get("artifact_id")
            or f"art_{hashlib.sha256(candidate.canonical_url.encode()).hexdigest()[:12]}"
        )
        return AcquisitionState.ACQUIRED, art_id, existing_text.strip(), []

    url_l = candidate.canonical_url.lower()
    if "youtube.com/" in url_l or "youtu.be/" in url_l:
        return (
            AcquisitionState.METADATA_ONLY,
            None,
            None,
            ["YouTube discovery URL does not authorize downloading video bytes automatically."],
        )

    unsafe = _is_unsafe_url(candidate.canonical_url, max_length=2048)
    if unsafe is not None:
        return AcquisitionState.ACQUISITION_BLOCKED, None, None, [unsafe]

    if candidate.canonical_url.startswith("local://"):
        return AcquisitionState.METADATA_ONLY, None, None, ["Local file bytes not mounted."]

    try:
        async with httpx.AsyncClient(
            timeout=config.acquisition_timeout_seconds, follow_redirects=True
        ) as client:
            resp = await client.get(
                candidate.canonical_url,
                headers={"User-Agent": "HunarVerseAI-EducationalBot/0.1"},
            )
            resp.raise_for_status()
            ctype = (resp.headers.get("content-type") or "").lower()
            raw_bytes = resp.content[: config.max_acquisition_bytes]
            if "text/html" in ctype:
                text = _strip_html_to_text(raw_bytes.decode("utf-8", errors="ignore"))
            elif "text/plain" in ctype or "text/markdown" in ctype:
                text = raw_bytes.decode("utf-8", errors="ignore").strip()[:20_000]
            else:
                return (
                    AcquisitionState.PARTIALLY_ACQUIRED,
                    None,
                    None,
                    [f"Binary content-type '{ctype}' requires dedicated M04 extractor."],
                )
            if len(text) < 40:
                return (
                    AcquisitionState.METADATA_ONLY,
                    None,
                    None,
                    ["Fetched page contained insufficient readable instructional text."],
                )
            art_id = f"art_{hashlib.sha256(candidate.canonical_url.encode()).hexdigest()[:12]}"
            return AcquisitionState.ACQUIRED, art_id, text, []
    except Exception as exc:
        return (
            AcquisitionState.ACQUISITION_FAILED,
            None,
            None,
            [f"Authorized content fetch failed: {exc}"],
        )
