"""Persistent, atomic, semantically-indexed skill preparation cache extending data/cp3_cache/."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

PIPELINE_VERSION = "cp3_v2"
DEFAULT_TTL_SECONDS = 7 * 24 * 3600  # 7 days
SEMANTIC_SIMILARITY_THRESHOLD = 0.78

_PROFICIENCY_RANK = {"beginner": 1, "intermediate": 2, "advanced": 3}


class CacheLookupResult(BaseModel):
    """Structured outcome from looking up a skill preparation cache entry."""

    status: str  # EXACT_HIT | SEMANTIC_SHARED_HIT | MISS | INVALIDATED | PARTIAL_UPGRADE
    cache_key: str | None = None
    similarity: float | None = None
    payload: dict[str, Any] | None = None
    reason: str = ""
    reused_stages: list[str] = Field(default_factory=list)
    missing_stages: list[str] = Field(default_factory=list)
    lookup_ms: float = 0.0


def _atomic_write_json(target: Path, data: dict[str, Any]) -> None:
    """
    Input:
        target (Path): Destination JSON file path.
        data (dict[str, Any]): JSON-serializable payload.

    Processing:
        1. Write to a sibling temporary file and atomically replace `target` via `os.replace()`.

    Output:
        None.

    Edge Cases Considered:
        - Prevents partial/corrupt cache files on crashes or concurrent restarts.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """
    Input:
        a (list[float]): First embedding vector.
        b (list[float]): Second embedding vector.

    Processing:
        1. Compute normalized cosine similarity safely.

    Output:
        float: Similarity in `[-1.0, 1.0]` (`0.0` on empty/mismatched vectors).

    Edge Cases Considered:
        - Returns `0.0` on zero-norm or dimension mismatch.
    """
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _default_lang() -> str:
    """Return the single configured default teaching language code."""
    from backend.app.core.config import get_settings

    return (get_settings().default_teaching_language or "en-IN").strip().lower()


def compute_goal_key(
    raw_goal: str,
    proficiency_level: str,
    acquire_video: bool,
    preferred_language: str | None = None,
) -> str:
    """
    Input:
        raw_goal (str): Natural-language learning goal.
        proficiency_level (str): Requested proficiency (`beginner`, `intermediate`, `advanced`).
        acquire_video (bool): Whether video acquisition is requested.
        preferred_language (str): Teaching language code (e.g. `gu-IN`, `hi-IN`, `en-IN`).

    Processing:
        1. Hash canonical topic, proficiency level, video flag, and normalized language
           so courses prepared in different languages never collide in cache.

    Output:
        str: Stable 20-character hex cache key.

    Edge Cases Considered:
        - Case/whitespace normalized.
    """
    lang_norm = (preferred_language or _default_lang()).strip().lower()
    raw = (
        f"{raw_goal.strip().lower()}|{proficiency_level.strip().lower()}"
        f"|{bool(acquire_video)}|{lang_norm}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _payload_hash(payload: dict[str, Any]) -> str:
    """
    Input:
        payload (dict[str, Any]): Preparation payload excluding volatile cache metadata.

    Processing:
        1. Hash deterministic subset (`goal`, `counts`, `resources`, `knowledge_unit_ids`).

    Output:
        str: 16-char SHA-256 content integrity digest.

    Edge Cases Considered:
        - Never includes learner-specific overrides so personalization preserves validity.
    """
    core = {
        "counts": payload.get("counts"),
        "resources": payload.get("resources"),
        "knowledge_unit_ids": payload.get("knowledge_unit_ids"),
    }
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode("utf-8")).hexdigest()[:16]


async def _extract_canonical_topic(raw_goal: str) -> str | None:
    """
    Input:
        raw_goal (str): Learner goal in any language or script.

    Processing:
        1. Call the configured Sarvam reasoning model once to normalize the goal
           into a concise lowercase canonical topic phrase in English.
        2. Preserve distinct products, subtopics, and goals (no merging subtopics).
        3. Return `None` when API key is missing, call fails, or output is empty.

    Output:
        str | None: Normalized canonical topic string, or `None` on failure.
    """
    cleaned_goal = (raw_goal or "").strip()
    if not cleaned_goal or not os.getenv("SARVAM_API_KEY", "").strip():
        return None
    try:
        from backend.app.core.config import get_settings
        from backend.app.modules.m07_5_demo.sarvam_adapters import (
            generate_sarvam_reasoning_response,
        )

        settings = get_settings()
        raw, _latency = await generate_sarvam_reasoning_response(
            settings=settings,
            system_prompt=(
                "Return ONLY the exact product or skill subject from the user's message, "
                "translated to lowercase English if in another language. Include a subtopic "
                "ONLY when the user explicitly wrote it. Never invent, add, expand, or "
                "substitute words not present in the message. Omit verbs, learning words, "
                "proficiency levels, language names, and filler words. Return only the "
                "minimal subject phrase."
            ),
            user_prompt=cleaned_goal,
            max_tokens=16,
            timeout_seconds=8.0,
            temperature=0.0,
        )
        topic = " ".join((raw or "").strip().lower().strip(".\"'`").split())
        return topic if topic and len(topic) <= 80 else None
    except Exception:
        return None


async def _embed_goal_optional(goal_text: str) -> list[float] | None:
    """
    Input:
        goal_text (str): Natural-language learning goal string.

    Processing:
        1. Reuse existing `SarvamEmbeddingProvider` (`embeddinggemma-2`) when `SARVAM_API_KEY`
           is configured. Returns `None` gracefully on missing key or network error.

    Output:
        list[float] | None: 768-dim embedding vector or `None`.

    Edge Cases Considered:
        - Zero background Gemma calls; uses existing embedding endpoint only.
    """
    if not os.getenv("SARVAM_API_KEY", "").strip():
        return None
    try:
        from backend.app.core.config import get_settings
        from backend.app.providers.interfaces.models import EmbeddingRequest
        from backend.app.providers.sarvam.embeddings import SarvamEmbeddingProvider

        prov = SarvamEmbeddingProvider(get_settings())
        resp = await prov.embed(EmbeddingRequest(texts=[goal_text]))
        if resp.embeddings and resp.embeddings[0]:
            return list(resp.embeddings[0])
    except Exception:
        return None
    return None


class SkillPrepCache:
    """Multi-stage persistent skill preparation cache with semantic match & validation."""

    def __init__(self, cache_dir: Path, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        """
        Input:
            cache_dir (Path): Existing `data/cp3_cache/` directory.
            ttl_seconds (int): Entry freshness TTL in seconds (default 7 days).

        Processing:
            1. Configure cache directory, index file path, and per-key async lock table.

        Output:
            None.

        Edge Cases Considered:
            - Creates directory lazily on first write.
        """
        self.cache_dir = cache_dir
        self.index_path = cache_dir / "index.json"
        self.ttl_seconds = ttl_seconds
        self._locks: dict[str, asyncio.Lock] = {}

    def get_lock(self, key: str) -> asyncio.Lock:
        """
        Input:
            key (str): Canonical cache key.

        Processing:
            1. Return (or create) an `asyncio.Lock` preventing duplicate concurrent prep jobs.

        Output:
            asyncio.Lock: Per-key concurrency lock.

        Edge Cases Considered:
            - Safe for single-event-loop FastAPI async handlers.
        """
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    def _load_index(self) -> dict[str, dict[str, Any]]:
        """
        Input:
            None.

        Processing:
            1. Read `index.json` defensively; return empty dict if absent/corrupt.

        Output:
            dict[str, dict[str, Any]]: Mapping of `cache_key` -> metadata dict.

        Edge Cases Considered:
            - Never crashes on corrupt/empty index file.
        """
        if not self.index_path.exists():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _validate_entry(
        self, entry_meta: dict[str, Any], payload: dict[str, Any], video_cache_root: Path | None
    ) -> tuple[bool, str]:
        """
        Input:
            entry_meta (dict[str, Any]): Index metadata for the entry.
            payload (dict[str, Any]): Loaded cached JSON payload.
            video_cache_root (Path | None): Optional video cache directory to verify frames.

        Processing:
            1. Validate pipeline version, TTL freshness, non-zero discovered resources,
               content integrity hash, and existence of any referenced video frame files.

        Output:
            tuple[bool, str]: `(is_valid, reason)`.

        Edge Cases Considered:
            - Deleted frame files or incomplete 0-resource entries are rejected cleanly.
        """
        if entry_meta.get("pipeline_version") != PIPELINE_VERSION:
            return False, "pipeline_version_mismatch"
        age = time.time() - float(entry_meta.get("created_at", 0.0))
        if age > self.ttl_seconds:
            return False, "ttl_expired"
        counts = payload.get("counts") or {}
        if int(counts.get("discovered", 0)) <= 0:
            return False, "incomplete_zero_resources"
        expected_hash = entry_meta.get("content_hash")
        if expected_hash and _payload_hash(payload) != expected_hash:
            return False, "content_hash_mismatch"
        ve = payload.get("video_evidence") or {}
        if ve.get("acquired") and video_cache_root is not None:
            vid = str(ve.get("video_id", ""))
            for f in ve.get("frames") or []:
                fname = Path(str(f.get("url", ""))).name
                if vid and fname and not (video_cache_root / vid / "frames" / fname).exists():
                    return False, f"deleted_artifact:{vid}/{fname}"
        return True, "ok"

    def _personalize_payload(
        self, payload: dict[str, Any], learner_id: str, preferred_language: str
    ) -> dict[str, Any]:
        """
        Input:
            payload (dict[str, Any]): Shared cached educational payload.
            learner_id (str): Requesting learner ID (enforces learner isolation).
            preferred_language (str): Requesting learner's chosen teaching language.

        Processing:
            1. Shallow-copy payload and overwrite `learner_id`, `teaching_language`, and
               curriculum owner fields so shared knowledge never leaks learner state.

        Output:
            dict[str, Any]: Learner-isolated copy ready for `SESSION_MANAGER`.

        Edge Cases Considered:
            - Does not mutate cached payload on disk.
        """
        out = json.loads(json.dumps(payload))
        if isinstance(out.get("goal"), dict):
            out["goal"]["learner_id"] = learner_id
            out["goal"]["teaching_language"] = preferred_language
        if isinstance(out.get("curriculum"), dict):
            out["curriculum"]["learner_id"] = learner_id
        return out

    async def lookup(
        self,
        raw_goal: str,
        learner_id: str,
        preferred_language: str,
        proficiency_level: str,
        acquire_video: bool,
        video_cache_root: Path | None = None,
    ) -> CacheLookupResult:
        """
        Input:
            raw_goal (str): Natural-language learning goal.
            learner_id (str): Requesting learner ID.
            preferred_language (str): Learner's chosen teaching language.
            proficiency_level (str): Requested proficiency level.
            acquire_video (bool): Whether video acquisition is requested.
            video_cache_root (Path | None): Optional path to verify cached frame files exist.

        Processing:
            1. Check exact canonical key first (`EXACT_HIT`).
            2. If absent, embed `raw_goal` via existing `SarvamEmbeddingProvider` and compare
               against indexed entries using cosine similarity (`>= 0.78`).
            3. Enforce scope/proficiency gate: if learner asks for higher proficiency than
               cached entry, return `PARTIAL_UPGRADE` rather than false hit.
            4. Validate integrity, freshness, completeness, and artifact existence.

        Output:
            CacheLookupResult: Status, similarity, personalized payload, and stage breakdown.

        Edge Cases Considered:
            - Never treats corrupted, expired, incomplete, or deleted-artifact entries as hits.
        """
        t0 = time.perf_counter()
        exact_key = compute_goal_key(
            raw_goal, proficiency_level, acquire_video, preferred_language
        )
        index = self._load_index()
        reused = [
            "resource_discovery",
            "multimodal_ingestion",
            "knowledge_units_and_embeddings",
            "neo4j_graph_references",
            "curriculum_and_outcomes",
        ]

        # 1. Exact key match (fastest path, zero API calls)
        if exact_key in index and (self.cache_dir / f"{exact_key}.json").exists():
            meta = index[exact_key]
            try:
                payload = json.loads(
                    (self.cache_dir / f"{exact_key}.json").read_text(encoding="utf-8")
                )
            except Exception:
                return CacheLookupResult(
                    status="INVALIDATED",
                    cache_key=exact_key,
                    reason="corrupt_json",
                    lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
            ok, reason = self._validate_entry(meta, payload, video_cache_root)
            if not ok:
                return CacheLookupResult(
                    status="INVALIDATED",
                    cache_key=exact_key,
                    reason=reason,
                    missing_stages=["full_rebuild"],
                    lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
            return CacheLookupResult(
                status="EXACT_HIT",
                cache_key=exact_key,
                similarity=1.0,
                payload=self._personalize_payload(payload, learner_id, preferred_language),
                reason="exact_key_validated",
                reused_stages=reused,
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        # 2. Semantic skill match using existing Sarvam embeddinggemma-2
        if not index:
            return CacheLookupResult(
                status="MISS",
                reason="empty_cache_index",
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )
        q_vec = await _embed_goal_optional(raw_goal)
        if not q_vec:
            return CacheLookupResult(
                status="MISS",
                reason="no_exact_match_and_embeddings_unavailable",
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        req_canonical = await _extract_canonical_topic(raw_goal)
        if not req_canonical:
            return CacheLookupResult(
                status="MISS",
                reason="canonical_topic_unavailable",
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        best_key: str | None = None
        best_sim = -1.0
        req_lang_norm = (preferred_language or _default_lang()).strip().lower()
        req_prof = proficiency_level.strip().lower()
        for k, meta in index.items():
            cached_lang = str(meta.get("preferred_language", "")).strip().lower()
            # Never reuse entries with missing or mismatched language (HV-002 / HV-015).
            if not cached_lang or cached_lang != req_lang_norm:
                continue
            cached_prof_chk = str(meta.get("proficiency_level", "")).strip().lower()
            # Never reuse entries for a different proficiency level on semantic match (HV-015).
            if not cached_prof_chk or cached_prof_chk != req_prof:
                continue
            # Require exact canonical topic equality across any language or script (HV-015).
            cached_canonical = str(meta.get("canonical_topic", "")).strip().lower()
            if not cached_canonical or cached_canonical != req_canonical:
                continue
            vec = meta.get("embedding")
            if not isinstance(vec, list):
                continue
            sim = _cosine_similarity(q_vec, vec)
            if sim > best_sim:
                best_sim = sim
                best_key = k

        if best_key is None or best_sim < SEMANTIC_SIMILARITY_THRESHOLD:
            return CacheLookupResult(
                status="MISS",
                similarity=round(max(0.0, best_sim), 4),
                reason="below_semantic_threshold",
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        meta = index[best_key]
        cached_prof = str(meta.get("proficiency_level", "beginner")).lower()
        req_prof = proficiency_level.strip().lower()
        if _PROFICIENCY_RANK.get(req_prof, 1) > _PROFICIENCY_RANK.get(cached_prof, 1):
            return CacheLookupResult(
                status="PARTIAL_UPGRADE",
                cache_key=best_key,
                similarity=round(best_sim, 4),
                reason=f"proficiency_upgrade:{cached_prof}->{req_prof}",
                reused_stages=["base_resources"],
                missing_stages=["supplementary_advanced_discovery", "curriculum_rebuild"],
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        entry_file = self.cache_dir / f"{best_key}.json"
        if not entry_file.exists():
            return CacheLookupResult(
                status="INVALIDATED",
                cache_key=best_key,
                reason="missing_payload_file",
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )
        try:
            payload = json.loads(entry_file.read_text(encoding="utf-8"))
        except Exception:
            return CacheLookupResult(
                status="INVALIDATED",
                cache_key=best_key,
                reason="corrupt_json",
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )
        ok, reason = self._validate_entry(meta, payload, video_cache_root)
        if not ok:
            return CacheLookupResult(
                status="INVALIDATED",
                cache_key=best_key,
                reason=reason,
                lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
            )

        return CacheLookupResult(
            status="SEMANTIC_SHARED_HIT",
            cache_key=best_key,
            similarity=round(best_sim, 4),
            payload=self._personalize_payload(payload, learner_id, preferred_language),
            reason="semantic_match_validated",
            reused_stages=reused,
            lookup_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

    async def save(
        self,
        raw_goal: str,
        proficiency_level: str,
        acquire_video: bool,
        payload: dict[str, Any],
        preferred_language: str | None = None,
    ) -> str | None:
        """
        Input:
            raw_goal (str): Natural-language learning goal.
            proficiency_level (str): Proficiency level tag.
            acquire_video (bool): Video acquisition flag.
            payload (dict[str, Any]): Completed preparation response payload.
            preferred_language (str): Teaching language code stored in cache key & metadata.

        Processing:
            1. Skip saving incomplete/zero-resource preparations.
            2. Compute content hash and optional `SarvamEmbeddingProvider` goal vector.
            3. Atomically write `<cache_key>.json` and update `index.json`.

        Output:
            str | None: Saved `cache_key`, or `None` when skipped as incomplete.

        Edge Cases Considered:
            - Atomic writes prevent torn JSON across crashes/restarts.
        """
        counts = payload.get("counts") or {}
        if int(counts.get("discovered", 0)) <= 0:
            return None
        lang_norm = (preferred_language or _default_lang()).strip().lower()
        key = compute_goal_key(raw_goal, proficiency_level, acquire_video, lang_norm)
        emb = await _embed_goal_optional(raw_goal)
        canonical_topic = await _extract_canonical_topic(raw_goal)
        _atomic_write_json(self.cache_dir / f"{key}.json", payload)
        index = self._load_index()
        index[key] = {
            "cache_key": key,
            "normalized_goal": raw_goal.strip().lower(),
            "target_skill": str((payload.get("curriculum") or {}).get("target_skill", "")),
            "canonical_topic": canonical_topic or "",
            "proficiency_level": proficiency_level.strip().lower(),
            "preferred_language": lang_norm,
            "acquire_video": bool(acquire_video),
            "pipeline_version": PIPELINE_VERSION,
            "content_hash": _payload_hash(payload),
            "created_at": time.time(),
            "discovered_count": int(counts.get("discovered", 0)),
            "acquired_count": int(counts.get("acquired", 0)),
            "embedding": emb,
        }
        _atomic_write_json(self.index_path, index)
        return key
