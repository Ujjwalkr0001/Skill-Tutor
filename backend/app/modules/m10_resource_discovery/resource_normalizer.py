"""Normalizes and deduplicates raw search provider items into ResourceCandidate records."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.app.modules.m10_resource_discovery.schemas import (
    ResourceCandidate,
    SearchQuery,
    SearchResourceType,
)

_TRACKING_PARAMS: frozenset[str] = frozenset(
    {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid"}
)


def canonicalize_url(raw_url: str) -> str:
    """
    Input:
        raw_url (str): Incoming URL from a search provider.

    Processing:
        1. Lowercase scheme and hostname, strip fragment, drop common tracking query params.

    Output:
        str: Canonicalized URL string suitable for deduplication.

    Edge Cases Considered:
        - Preserves meaningful params such as YouTube `?v=<id>`.
        - Blank URLs return `""`.
    """
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    parts = urlsplit(cleaned)
    kept_query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), netloc, path, urlencode(kept_query), ""))


def normalize_search_results(
    raw_hits: list[tuple[SearchQuery, str, dict[str, Any]]],
) -> list[ResourceCandidate]:
    """
    Input:
        raw_hits (list[tuple[SearchQuery, str, dict[str, Any]]]):
            Tuples of `(query, provider_name, raw_item_dict)`.

    Processing:
        1. Canonicalize URLs and map known fields strictly.
        2. Preserve unknown metadata (`author`, `duration`, `date`, `licensing`) as `None`/unknown.

    Output:
        list[ResourceCandidate]: Normalized candidates preserving provenance.

    Edge Cases Considered:
        - Never fabricates authors, durations, publication dates, or licenses.
    """
    candidates: list[ResourceCandidate] = []
    for query, provider_name, item in raw_hits:
        raw_url = str(item.get("url") or "").strip()
        canon_url = canonicalize_url(raw_url)
        rt_raw = str(item.get("resource_type") or query.intended_resource_type.value).lower()
        try:
            rtype = SearchResourceType(rt_raw)
        except ValueError:
            rtype = query.intended_resource_type

        dur_raw = item.get("duration_seconds")
        duration = (
            int(dur_raw)
            if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool) and dur_raw >= 0
            else None
        )
        metadata: dict[str, Any] = {}
        if item.get("provider_resource_id"):
            metadata["provider_resource_id"] = str(item["provider_resource_id"])
        candidates.append(
            ResourceCandidate(
                title=str(item.get("title") or "").strip() or canon_url,
                canonical_url=canon_url,
                provider=provider_name,
                resource_type=rtype,
                description=str(item["description"]).strip() if item.get("description") else None,
                author_or_publisher=(
                    str(item["author_or_publisher"]).strip()
                    if item.get("author_or_publisher")
                    else None
                ),
                language=str(item["language"]).strip() if item.get("language") else None,
                duration_seconds=duration,
                publication_date=(
                    str(item["publication_date"]).strip() if item.get("publication_date") else None
                ),
                discovery_query_id=query.query_id,
                target_competencies=(
                    [query.target_competency] if query.target_competency else []
                ),
                available_modalities=[rtype.value],
                licensing_status=str(item.get("licensing_status") or "unknown"),
                metadata=metadata,
            )
        )
    return candidates


def deduplicate_resource_candidates(
    candidates: list[ResourceCandidate],
) -> tuple[list[ResourceCandidate], list[tuple[ResourceCandidate, str]]]:
    """
    Input:
        candidates (list[ResourceCandidate]): Normalized candidates from one or more providers.

    Processing:
        1. Deduplicate by canonical URL and by `(provider, provider_resource_id)`.

    Output:
        tuple[list[ResourceCandidate], list[tuple[ResourceCandidate, str]]]:
            `(unique_candidates, dropped_duplicates_with_reason)`.

    Edge Cases Considered:
        - Merges target competencies when duplicate URLs appear for different queries.
    """
    unique: list[ResourceCandidate] = []
    dropped: list[tuple[ResourceCandidate, str]] = []
    by_url: dict[str, ResourceCandidate] = {}
    by_pid: dict[tuple[str, str], ResourceCandidate] = {}

    for cand in candidates:
        pid = cand.metadata.get("provider_resource_id")
        if cand.canonical_url and cand.canonical_url in by_url:
            existing = by_url[cand.canonical_url]
            for comp in cand.target_competencies:
                if comp not in existing.target_competencies:
                    existing.target_competencies.append(comp)
            dropped.append((cand, "Duplicate canonical URL."))
            continue
        if pid and (cand.provider, str(pid)) in by_pid:
            dropped.append((cand, "Duplicate provider resource ID."))
            continue
        unique.append(cand)
        if cand.canonical_url:
            by_url[cand.canonical_url] = cand
        if pid:
            by_pid[(cand.provider, str(pid))] = cand
    return unique, dropped
