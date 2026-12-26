"""URL validation, YouTube video ID extraction, canonicalization, and SSRF guards."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m03_resources.enums import ResourceType

_ALLOWED_SCHEMES = frozenset({"http", "https"})
_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
        "www.youtu.be",
    }
)
_YOUTUBE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
_TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "si",
        "feature",
    }
)
_BLOCKED_HOSTNAMES = frozenset({"localhost", "metadata.google.internal"})


def _is_unsafe_ip(host: str) -> bool:
    """
    Input:
        host (str):
            Hostname or IP literal extracted from a URL.

    Processing:
        1. Attempt to parse `host` as an IPv4 or IPv6 address.
        2. Return True if it is loopback, private, link-local, multicast,
           reserved, or unspecified.
        3. Return False when `host` is not a literal IP address.

    Output:
        bool:
            True if the literal IP represents an unsafe internal destination.

    Edge Cases Considered:
        - Blocks cloud metadata endpoints such as `169.254.169.254` and `127.0.0.1`.
    """
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_youtube_hostname(hostname: str) -> bool:
    """
    Input:
        hostname (str):
            Lowercase hostname extracted from a parsed URL.

    Processing:
        1. Check exact membership against `_YOUTUBE_HOSTS`.

    Output:
        bool:
            True only for genuine YouTube hostnames, False for lookalikes.

    Edge Cases Considered:
        - Rejects malicious domains like `evil-youtube.com` or `youtube.com.attacker.net`.
    """
    return hostname.lower().rstrip(".") in _YOUTUBE_HOSTS


def extract_youtube_video_id(url: str) -> str:
    """
    Input:
        url (str):
            Candidate YouTube URL in watch, short (`youtu.be`), or shorts format.

    Processing:
        1. Parse URL and verify its hostname via `validate_youtube_hostname()`.
        2. Extract video ID from `v` query parameter (`watch`), path segment
           (`youtu.be/<id>`), or `/shorts/<id>`.
        3. Validate the extracted ID matches the 11-character YouTube ID pattern.

    Output:
        str:
            Validated 11-character YouTube video identifier.

    Edge Cases Considered:
        - Rejects missing, malformed, or overlong video IDs with ValidationError.
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().rstrip(".")
    if not validate_youtube_hostname(host):
        raise ValidationError(
            message="URL hostname is not a supported YouTube domain.",
            details={"hostname": host},
        )

    video_id: str | None = None
    path_segments = [seg for seg in parts.path.split("/") if seg]

    if host.endswith("youtu.be"):
        if path_segments:
            video_id = path_segments[0]
    elif path_segments and path_segments[0] == "watch":
        query_map = dict(parse_qsl(parts.query, keep_blank_values=False))
        video_id = query_map.get("v")
    elif len(path_segments) >= 2 and path_segments[0] == "shorts":
        video_id = path_segments[1]

    if not video_id or not _YOUTUBE_ID_PATTERN.match(video_id):
        raise ValidationError(
            message="Could not extract a valid YouTube video identifier from URL.",
            details={"url": "invalid_youtube_video_id"},
        )
    return video_id


def normalize_youtube_url(video_id: str, start_seconds: int | None = None) -> str:
    """
    Input:
        video_id (str):
            Validated 11-character YouTube video identifier.
        start_seconds (int | None):
            Optional explicit start timestamp preserved from the source URL.

    Processing:
        1. Build canonical `https://www.youtube.com/watch?v=<video_id>` URL.
        2. Append `t=<start_seconds>s` only if a positive start timestamp was given.

    Output:
        str:
            Canonical YouTube watch URL.

    Edge Cases Considered:
        - Strips irrelevant tracking parameters so equivalent URLs deduplicate reliably.
    """
    params = [("v", video_id)]
    if start_seconds is not None and start_seconds > 0:
        params.append(("t", f"{start_seconds}s"))
    return urlunsplit(("https", "www.youtube.com", "/watch", urlencode(params), ""))


def _extract_start_timestamp(query: str) -> int | None:
    """
    Input:
        query (str):
            Raw URL query string.

    Processing:
        1. Look for `t` or `start` parameter and parse numeric seconds if present.

    Output:
        int | None:
            Start timestamp in seconds or None if absent/unparseable.

    Edge Cases Considered:
        - Accepts formats like `t=42` and `t=42s`; ignores malformed values safely.
    """
    query_map = dict(parse_qsl(query, keep_blank_values=False))
    raw = query_map.get("t") or query_map.get("start")
    if not raw:
        return None
    cleaned = raw.strip().lower().rstrip("s")
    if cleaned.isdigit():
        return int(cleaned)
    return None


def parse_resource_url(raw_url: str) -> tuple[ResourceType, str, str | None]:
    """
    Input:
        raw_url (str):
            Client-submitted resource URL (YouTube or website).

    Processing:
        1. Strip whitespace and parse with `urlsplit`.
        2. Enforce `http`/`https` scheme, non-empty hostname, and no embedded credentials.
        3. Reject localhost, cloud metadata hostnames, and unsafe literal IP ranges.
        4. If hostname matches YouTube, extract video ID and return canonical YouTube URL.
        5. Otherwise remove known tracking query parameters and return WEBSITE URL.

    Output:
        tuple[ResourceType, str, str | None]:
            `(resource_type, normalized_url, external_video_id)`.

    Edge Cases Considered:
        - Rejects `file://`, `ftp://`, `javascript:`, embedded user:pass, and SSRF targets.
        - Preserves meaningful non-tracking query parameters on website URLs.
    """
    cleaned = raw_url.strip()
    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise ValidationError(
            message=f"Unsupported URL scheme: '{scheme}'. Only http and https are allowed.",
            details={"scheme": scheme},
        )

    if parts.username is not None or parts.password is not None:
        raise ValidationError(
            message="URLs containing embedded credentials are not allowed.",
            details={"url": "embedded_credentials"},
        )

    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise ValidationError(
            message="URL must contain a valid hostname.",
            details={"url": "missing_hostname"},
        )

    if host in _BLOCKED_HOSTNAMES or host.endswith(".localhost") or _is_unsafe_ip(host):
        raise ValidationError(
            message="URL targets a disallowed local or private network address.",
            details={"hostname": host},
        )

    if validate_youtube_hostname(host):
        video_id = extract_youtube_video_id(cleaned)
        start_ts = _extract_start_timestamp(parts.query)
        canonical = normalize_youtube_url(video_id, start_ts)
        return ResourceType.YOUTUBE, canonical, video_id

    kept_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS
    ]
    normalized_path = parts.path or "/"
    normalized_url = urlunsplit(
        (scheme, parts.netloc.lower(), normalized_path, urlencode(kept_params), "")
    )
    return ResourceType.WEBSITE, normalized_url, None
