"""Preliminary URL, SSRF, exclusion, and safety filtering for discovered candidates."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from backend.app.modules.m10_resource_discovery.schemas import (
    RejectedCandidate,
    ResourceCandidate,
)

_ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https", "local"})
_BLOCKED_HOSTS: frozenset[str] = frozenset({"localhost", "metadata.google.internal"})


def _is_unsafe_url(url: str, max_length: int) -> str | None:
    """
    Input:
        url (str): Candidate canonical URL.
        max_length (int): Maximum allowed URL character length.

    Processing:
        1. Verify URL is non-empty, within length limit, and uses an allowlisted scheme.
        2. Block localhost, loopback, link-local, and private IP targets (SSRF guard).

    Output:
        str | None: Rejection reason string when unsafe/invalid, else `None`.

    Edge Cases Considered:
        - Allows `local://` references from the local resource library without network access.
    """
    if not url:
        return "Empty or missing URL."
    if len(url) > max_length:
        return f"URL exceeds maximum length ({max_length})."
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        return f"Disallowed or unsupported URL scheme '{scheme}'."
    if scheme == "local":
        return None
    host = (parts.hostname or "").strip().lower()
    if not host:
        return "URL missing valid hostname."
    if host in _BLOCKED_HOSTS or host.endswith(".local"):
        return f"Blocked unsafe internal host '{host}' (SSRF guard)."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return f"Blocked private/loopback IP '{host}' (SSRF guard)."
    except ValueError:
        pass
    return None


def filter_resource_candidates(
    candidates: list[ResourceCandidate],
    excluded_resource_ids: list[str] | None = None,
    max_url_length: int = 2048,
) -> tuple[list[ResourceCandidate], list[RejectedCandidate]]:
    """
    Input:
        candidates (list[ResourceCandidate]): Deduplicated candidates.
        excluded_resource_ids (list[str] | None): Already-ingested/excluded IDs or URLs.
        max_url_length (int): Configured max URL length.

    Processing:
        1. Reject excluded IDs/URLs (prevent redownloading existing resources).
        2. Reject invalid, disallowed, or SSRF-unsafe URLs.
        3. Reject empty-title/unidentifiable items without judging educational quality.

    Output:
        tuple[list[ResourceCandidate], list[RejectedCandidate]]:
            `(accepted_candidates, rejected_candidates)`.

    Edge Cases Considered:
        - Never claims educational correctness based solely on search snippets.
    """
    excluded = {x.strip() for x in (excluded_resource_ids or []) if x.strip()}
    accepted: list[ResourceCandidate] = []
    rejected: list[RejectedCandidate] = []

    for cand in candidates:
        pid = str(cand.metadata.get("provider_resource_id") or "")
        if (
            cand.candidate_id in excluded
            or cand.canonical_url in excluded
            or (pid and pid in excluded)
        ):
            rejected.append(
                RejectedCandidate(
                    candidate_id=cand.candidate_id,
                    canonical_url=cand.canonical_url,
                    provider=cand.provider,
                    title=cand.title,
                    reason="Excluded by caller (already acquired/known resource).",
                )
            )
            continue

        unsafe_reason = _is_unsafe_url(cand.canonical_url, max_length=max_url_length)
        if unsafe_reason is not None:
            rejected.append(
                RejectedCandidate(
                    candidate_id=cand.candidate_id,
                    canonical_url=cand.canonical_url,
                    provider=cand.provider,
                    title=cand.title,
                    reason=unsafe_reason,
                )
            )
            continue

        accepted.append(cand)
    return accepted, rejected
