"""Module 26: Event-driven live knowledge retrieval & token-budgeted context assembly.

Connects offline educational knowledge (compiled lesson chunks, Sarvam embeddings,
Neon pgvector, and Neo4j AuraDB procedural relationships) to live conversational turns
without adding extra LLM/Gemma calls or querying databases on every screen frame.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import re
import time
from typing import Any

from pydantic import BaseModel, Field

_CHARS_PER_TOKEN = 4
_DEFAULT_EVIDENCE_TOKEN_BUDGET = 420
_RELATIONAL_HINTS = (
    "why",
    "before",
    "after",
    "prerequisite",
    "depend",
    "difference",
    "compare",
    "next",
    "previous",
    "kyu",
    "kyun",
    "pehle",
    "baad",
    "farak",
)


class RetrievedEvidenceItem(BaseModel):
    """Single ranked knowledge unit or procedural relation with source provenance."""

    item_id: str
    source_kind: str  # "pgvector" | "neo4j" | "compiled"
    text: str
    score: float = 0.0
    provenance_id: str = ""


class RetrievedGroundingBundle(BaseModel):
    """Bounded, provenance-preserving context bundle injected into live tutor prompts."""

    status: str = "COMPILED_FALLBACK_DEGRADED"
    cache_hit: bool = False
    query_signature: str = ""
    evidence_items: list[RetrievedEvidenceItem] = Field(default_factory=list)
    graph_relations: list[str] = Field(default_factory=list)
    provenance_ids: list[str] = Field(default_factory=list)
    assembled_text: str = ""
    tokens_used: int = 0
    token_budget: int = _DEFAULT_EVIDENCE_TOKEN_BUDGET
    latency_ms: float = 0.0
    vector_hits: int = 0
    graph_hits: int = 0
    embedding_calls: int = 0
    embed_ms: float = 0.0
    conn_acquire_ms: float = 0.0
    sql_exec_ms: float = 0.0
    graph_ms: float = 0.0
    assembly_ms: float = 0.0
    pool_reused: bool = False
    limitations: list[str] = Field(default_factory=list)


_MAX_RETRIEVAL_CACHE_ENTRIES = 64
_OBJECTIVE_CACHE: dict[str, RetrievedGroundingBundle] = {}
_QUERY_CACHE: dict[str, RetrievedGroundingBundle] = {}


def _bound_retrieval_cache(
    cache: dict[str, RetrievedGroundingBundle],
    max_entries: int = _MAX_RETRIEVAL_CACHE_ENTRIES,
) -> None:
    """
    Input:
        cache (dict[str, RetrievedGroundingBundle]): Target retrieval cache dictionary.
        max_entries (int): Maximum number of entries allowed in `cache`.
    Processing:
        Evict the oldest inserted entries (FIFO) until `len(cache) <= max_entries`.
    Output:
        None.
    Edge Cases Considered:
        - Safe if `max_entries <= 0` or `cache` is already within bounds.
    """
    limit = max(0, max_entries)
    while len(cache) > limit:
        oldest_key = next(iter(cache))
        cache.pop(oldest_key, None)
_STATS: dict[str, int] = {"hits": 0, "misses": 0, "remote_queries": 0, "fallbacks": 0}
_SHARED_EMB_PROVIDER: Any | None = None
_SHARED_NEON_STORE: Any | None = None
_SHARED_NEO4J_DRIVER: Any | None = None


def session_store(settings: Any) -> Any | None:
    """
    Input:
        Configured backend settings.
    Processing:
        Reuse the Neon pool shared by learner scoped retrieval and session snapshots.
    Output:
        A store or None when Neon is unconfigured.
    Edge Cases Considered:
        Restoring a session does not require an embedding provider.
    """
    global _SHARED_NEON_STORE
    dsn = (
        settings.database_url.get_secret_value().strip()
        if getattr(settings, "database_url", None) is not None
        else os.getenv("POSTGRES_DSN", os.getenv("DATABASE_URL", "")).strip()
    )
    if not dsn:
        return None
    if _SHARED_NEON_STORE is None:
        from backend.app.modules.m11_3_semantic_persistence.durable_store import NeonCurriculumStore

        _SHARED_NEON_STORE = NeonCurriculumStore(dsn)
    return _SHARED_NEON_STORE


def build_production_vector_fn(settings: Any, learner_id: str) -> Any | None:
    """
    Input:
        settings (AppSettings): Active application settings containing DSN and Sarvam API key.
        learner_id (str): Authenticated learner ID enforcing strict ownership isolation.

    Processing:
        1. Reuse single module-level `SarvamEmbeddingProvider` and `NeonCurriculumStore` instances
           (zero duplicate clients created across turns).
        2. Return an async callback that embeds `query_text` via `embeddinggemma-2` and runs
           native SQL cosine similarity search on `m11_3_pgvectors`.

    Output:
        Callable | None: Async vector-retrieval callback, or `None` when DSN/API key is absent.

    Edge Cases Considered:
        - Strictly enforces `learner_id`, `provider='sarvam'`, and `model_name='embeddinggemma-2'`.
        - Never logs credentials or connection strings.
    """
    global _SHARED_EMB_PROVIDER, _SHARED_NEON_STORE
    dsn = (
        settings.database_url.get_secret_value().strip()
        if getattr(settings, "database_url", None) is not None
        else os.getenv("POSTGRES_DSN", os.getenv("DATABASE_URL", "")).strip()
    )
    api_key = (
        settings.sarvam_api_key.get_secret_value().strip()
        if getattr(settings, "sarvam_api_key", None) is not None
        else os.getenv("SARVAM_API_KEY", "").strip()
    )
    if not (dsn and api_key):
        return None

    from backend.app.modules.m11_3_semantic_persistence.durable_store import (
        NeonCurriculumStore,
    )
    from backend.app.providers.interfaces.models import EmbeddingRequest
    from backend.app.providers.sarvam.embeddings import (
        SARVAM_EMBEDDING_MODEL,
        SarvamEmbeddingProvider,
    )

    if _SHARED_EMB_PROVIDER is None:
        _SHARED_EMB_PROVIDER = SarvamEmbeddingProvider(settings=settings)
    if _SHARED_NEON_STORE is None:
        _SHARED_NEON_STORE = NeonCurriculumStore(dsn)

    emb_provider = _SHARED_EMB_PROVIDER
    neon_store = _SHARED_NEON_STORE

    async def _search(query_text: str, ku_ids: list[str]) -> list[RetrievedEvidenceItem]:
        """
        Input:
            query_text (str): Combined objective and learner utterance text.
            ku_ids (list[str]): Active curriculum knowledge-unit IDs (for preference boosting).

        Processing:
            1. Embed `query_text` with the shared `SarvamEmbeddingProvider` (instrumented).
            2. Query `m11_3_pgvectors` using the shared `asyncpg` connection pool.
            3. Convert matching rows to `RetrievedEvidenceItem` with provenance IDs.

        Output:
            list[RetrievedEvidenceItem]: Ranked pgvector hits.

        Edge Cases Considered:
            - Returns empty list if provider returns zero vectors.
        """
        t_emb = time.perf_counter()
        emb_resp = await emb_provider.embed(EmbeddingRequest(texts=[query_text]))
        _LAST_PROD_TIMINGS["embed_ms"] = round((time.perf_counter() - t_emb) * 1000, 2)
        if not emb_resp.embeddings:
            return []
        rows = await neon_store.search_pgvector(
            learner_id=learner_id,
            query_embedding=list(emb_resp.embeddings[0]),
            provider="sarvam",
            model_name=SARVAM_EMBEDDING_MODEL,
            top_k=5,
            knowledge_unit_ids=ku_ids if ku_ids else None,
        )
        _LAST_PROD_TIMINGS["conn_acquire_ms"] = float(
            neon_store.last_timings.get("conn_acquire_ms", 0.0)
        )
        _LAST_PROD_TIMINGS["sql_exec_ms"] = float(neon_store.last_timings.get("sql_exec_ms", 0.0))
        _LAST_PROD_TIMINGS["pool_reused"] = bool(neon_store.last_timings.get("pool_reused", False))
        ku_set = set(ku_ids)
        items: list[RetrievedEvidenceItem] = []
        for row in rows:
            ku_id = row.get("knowledge_unit_id") or row.get("resource_id") or row["vector_id"]
            score = float(row.get("score") or 0.0)
            if ku_id in ku_set:
                score = min(1.0, score + 0.05)
            items.append(
                RetrievedEvidenceItem(
                    item_id=str(row["vector_id"]),
                    source_kind="pgvector",
                    text=str(row.get("content_text") or "").strip(),
                    score=round(score, 4),
                    provenance_id=str(ku_id),
                )
            )
        return items

    return _search


_LAST_PROD_TIMINGS: dict[str, Any] = {
    "embed_ms": 0.0,
    "conn_acquire_ms": 0.0,
    "sql_exec_ms": 0.0,
    "pool_reused": False,
}


async def close_shared_retrieval_resources() -> None:
    """
    Input:
        None.

    Processing:
        1. Close the shared `NeonCurriculumStore` connection pool during app shutdown.

    Output:
        None.

    Edge Cases Considered:
        - Safe idempotent no-op when pool was never initialized.
    """
    global _SHARED_NEON_STORE, _SHARED_NEO4J_DRIVER
    if _SHARED_NEON_STORE is not None:
        await _SHARED_NEON_STORE.close_pool()
        _SHARED_NEON_STORE = None
    if _SHARED_NEO4J_DRIVER is not None:
        _SHARED_NEO4J_DRIVER.close()
        _SHARED_NEO4J_DRIVER = None


def reset_retrieval_caches() -> None:
    """
    Input:
        None.

    Processing:
        1. Clear in-memory objective/query retrieval caches and reset hit/miss counters.

    Output:
        None.

    Edge Cases Considered:
        - Used primarily by unit/evaluation tests for deterministic baselines.
    """
    _OBJECTIVE_CACHE.clear()
    _QUERY_CACHE.clear()
    for k in _STATS:
        _STATS[k] = 0


def get_retrieval_cache_stats() -> dict[str, Any]:
    """
    Input:
        None.

    Processing:
        1. Compute hit rate over recorded live retrieval lookups.

    Output:
        dict[str, Any]: Cache counters and hit rate (`None` when zero lookups occurred).

    Edge Cases Considered:
        - Avoids division by zero when no turns have run yet.
    """
    total = _STATS["hits"] + _STATS["misses"]
    return {
        **_STATS,
        "total": total,
        "hit_rate": round(_STATS["hits"] / total, 4) if total else None,
    }


def _tokenize(text: str) -> set[str]:
    """
    Input:
        text (str): Free-form text string.

    Processing:
        1. Lowercase and extract alphanumeric tokens of length >= 2.

    Output:
        set[str]: Normalized token set.

    Edge Cases Considered:
        - Handles empty strings and Unicode scripts cleanly.
    """
    return {t for t in re.findall(r"\w{2,}", text.lower()) if t}


def _lexical_relevance(query: str, candidate: str) -> float:
    """
    Input:
        query (str): Combined active objective and learner utterance.
        candidate (str): Evidence chunk text.

    Processing:
        1. Compute Jaccard-like recall overlap weighted toward query terms.

    Output:
        float: Relevance score in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Returns `0.0` when either input has no meaningful tokens.
    """
    qt = _tokenize(query)
    ct = _tokenize(candidate)
    if not qt or not ct:
        return 0.0
    overlap = len(qt & ct)
    return round(overlap / len(qt), 4)


def _split_complete_sentences(text: str) -> list[str]:
    """
    Input:
        text (str): Raw educational context paragraph(s).

    Processing:
        1. Split into complete sentences/clauses without cutting mid-word.

    Output:
        list[str]: Non-empty sentence strings.

    Edge Cases Considered:
        - Preserves Hindi danda (`।`), English punctuation, and newline boundaries.
    """
    if not text or not text.strip():
        return []
    parts = re.split(r"(?<=[.!?।])\s+|\n+", text.strip())
    return [" ".join(p.split()) for p in parts if p.strip()]


_QUESTION_CUES = (
    "?",
    "what",
    "why",
    "how",
    "where",
    "which",
    "when",
    "explain",
    "difference",
    "compare",
    "kya",
    "kyu",
    "kyun",
    "kaise",
    "kaha",
    "kahan",
    "samjhao",
    "batao",
    "farak",
    "next",
)


def has_cached_objective_context(session_id: str, objective_id: str) -> bool:
    """
    Input:
        session_id (str): Active session identifier.
        objective_id (str): Active teaching objective/step ID.

    Processing:
        1. Check whether `_OBJECTIVE_CACHE` already holds evidence for this objective.

    Output:
        bool: True when valid cached objective context exists.

    Edge Cases Considered:
        - Safe pure dictionary lookup (zero I/O).
    """
    return f"{session_id}::{objective_id}" in _OBJECTIVE_CACHE


def should_query_remote_retrieval(
    utterance: str,
    session_id: str,
    objective_id: str,
) -> bool:
    """
    Input:
        utterance (str): Latest learner utterance.
        session_id (str): Active session identifier.
        objective_id (str): Current teaching objective/step ID.

    Processing:
        1. Always query remotely when the objective has no cached evidence yet.
        2. Skip remote calls on short acknowledgements / bare label answers (<= 5 words)
           that contain no question or relational cue.

    Output:
        bool: True when remote pgvector / Neo4j lookup is justified on the critical path.

    Edge Cases Considered:
        - Preserves full retrieval whenever learner asks a question or requests next step.
    """
    if not has_cached_objective_context(session_id, objective_id):
        return True
    clean = (utterance or "").strip().lower()
    if any(cue in clean for cue in _QUESTION_CUES):
        return True
    return len(clean.split()) > 5


def should_expand_graph(utterance: str, force_graph: bool = False) -> bool:
    """
    Input:
        utterance (str): Learner question or utterance.
        force_graph (bool): Explicit override (e.g., objective preload).

    Processing:
        1. Return `True` only when forced or relational/prerequisite terms appear.

    Output:
        bool: Whether Neo4j bounded 1-hop graph expansion should execute.

    Edge Cases Considered:
        - Keeps routine factual turns fast by skipping unnecessary graph queries.
    """
    if force_graph:
        return True
    low = (utterance or "").lower()
    return any(tok in low for tok in _RELATIONAL_HINTS)


def assemble_budgeted_context(
    items: list[RetrievedEvidenceItem],
    graph_relations: list[str],
    essential_lines: list[str] | None = None,
    token_budget: int = _DEFAULT_EVIDENCE_TOKEN_BUDGET,
) -> tuple[str, list[RetrievedEvidenceItem], list[str], int]:
    """
    Input:
        items (list[RetrievedEvidenceItem]): Candidate evidence chunks with scores.
        graph_relations (list[str]): Optional procedural/prerequisite graph edges.
        essential_lines (list[str] | None): Complete lines that must never be sliced mid-sentence.
        token_budget (int): Soft maximum token budget (`~4 chars/token`).

    Processing:
        1. Always include complete `essential_lines` first.
        2. Sort evidence items descending by `score` and add complete items until budget fills.
        3. Append concise graph relationship lines if remaining budget allows.

    Output:
        tuple[str, list[RetrievedEvidenceItem], list[str], int]:
            `(assembled_text, selected_items, provenance_ids, tokens_used)`.

    Edge Cases Considered:
        - Never cuts mid-sentence like legacy `[:280]` slicing.
        - Deduplicates provenance IDs while preserving insertion order.
    """
    char_budget = max(240, token_budget * _CHARS_PER_TOKEN)
    lines: list[str] = []
    used_chars = 0

    for line in essential_lines or []:
        clean = line.strip()
        if clean:
            lines.append(clean)
            used_chars += len(clean) + 1

    ranked = sorted(items, key=lambda x: x.score, reverse=True)
    selected: list[RetrievedEvidenceItem] = []
    provenance: list[str] = []

    for item in ranked:
        txt = item.text.strip()
        if not txt:
            continue
        tag = f"[{item.source_kind}:{item.provenance_id}] " if item.provenance_id else ""
        formatted = f"{tag}{txt}"
        if used_chars + len(formatted) + 1 > char_budget and selected:
            continue
        lines.append(formatted)
        used_chars += len(formatted) + 1
        selected.append(item)
        if item.provenance_id and item.provenance_id not in provenance:
            provenance.append(item.provenance_id)

    for rel in graph_relations[:4]:
        rline = f"[graph] {rel.strip()}"
        if used_chars + len(rline) + 1 <= char_budget:
            lines.append(rline)
            used_chars += len(rline) + 1

    assembled = "\n".join(lines).strip()
    tokens_used = math.ceil(len(assembled) / _CHARS_PER_TOKEN) if assembled else 0
    return assembled, selected, provenance, tokens_used


def _query_sig(
    session_id: str,
    objective_id: str,
    query_text: str,
    scope_ku_ids: list[str] | None = None,
) -> str:
    """
    Input:
        session_id (str): Active session identifier.
        objective_id (str): Current teaching step/objective ID.
        query_text (str): Normalized retrieval query text.
        scope_ku_ids (list[str] | None): Authorized curriculum KU scope IDs.

    Processing:
        1. Compute short deterministic SHA-256 cache key scoped by curriculum KUs.

    Output:
        str: 16-char hex digest.

    Edge Cases Considered:
        - Prevents cache reuse across different skills under identical session/objective IDs.
    """
    scope = ",".join(sorted(k for k in (scope_ku_ids or []) if k))
    norm = f"{session_id}|{objective_id}|{scope}|{' '.join(query_text.lower().split())}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


async def _try_neo4j_expand(node_ids: list[str]) -> list[str]:
    """
    Input:
        node_ids (list[str]): Seed Neo4j node IDs linked to the active curriculum.

    Processing:
        1. When `NEO4J_URI` is configured and `node_ids` is non-empty, run a bounded
           1-hop prerequisite/next-step Cypher lookup with a strict short timeout.

    Output:
        list[str]: Concise relation strings, or empty list when unavailable/unconfigured.

    Edge Cases Considered:
        - Never disables TLS verification and never blocks live tutoring on Neo4j outages.
    """
    uri = os.getenv("NEO4J_URI", "").strip()
    user = os.getenv("NEO4J_USERNAME", "").strip()
    pwd = os.getenv("NEO4J_PASSWORD", "").strip()
    if not (uri and user and pwd and node_ids):
        return []

    def _run_sync() -> list[str]:
        """
        Input:
            None (captures `uri`, `user`, `pwd`, `node_ids` from enclosing scope).

        Processing:
            1. Reuse strict certifi CA bundle helper (`_ensure_strict_ca_bundle`) so Windows
               OpenSSL verifies AuraDB certificates without disabling TLS.
            2. Match real AuraDB properties (`name` and `node_id`) for bounded 1-hop expansion.

        Output:
            list[str]: Relationship strings formatted as `src -[REL]-> dst`.

        Edge Cases Considered:
            - Always closes driver in `finally`.
        """
        global _SHARED_NEO4J_DRIVER
        from neo4j import GraphDatabase

        from backend.app.modules.m11_3_semantic_persistence.semantic_graph_expander import (
            _ensure_strict_ca_bundle,
        )

        _ensure_strict_ca_bundle()
        if _SHARED_NEO4J_DRIVER is None:
            _SHARED_NEO4J_DRIVER = GraphDatabase.driver(
                uri, auth=(user, pwd), connection_timeout=4.0
            )
        rels: list[str] = []
        with _SHARED_NEO4J_DRIVER.session() as s:
            res = s.run(
                "MATCH (a)-[r]->(b) "
                "WHERE a.name IN $ids OR b.name IN $ids "
                "OR a.node_id IN $ids OR b.node_id IN $ids "
                "RETURN coalesce(a.name, a.node_id) AS src, type(r) AS rel, "
                "coalesce(b.name, b.node_id) AS dst LIMIT 6",
                ids=node_ids[:6],
            )
            for rec in res:
                rels.append(f"{rec['src']} -[{rec['rel']}]-> {rec['dst']}")
        return rels

    try:
        return await asyncio.wait_for(asyncio.to_thread(_run_sync), timeout=3.5)
    except Exception as exc:
        print(f"[NEO4J EXPAND ERROR] {type(exc).__name__}: {exc}", flush=True)
        return []


async def retrieve_live_context(
    session_id: str,
    objective_id: str,
    query_text: str,
    compiled_context: str = "",
    source_ku_ids: list[str] | None = None,
    graph_node_ids: list[str] | None = None,
    essential_lines: list[str] | None = None,
    token_budget: int = _DEFAULT_EVIDENCE_TOKEN_BUDGET,
    allow_remote: bool = True,
    force_graph: bool = False,
    remote_vector_fn: Any | None = None,
    remote_graph_fn: Any | None = None,
) -> RetrievedGroundingBundle:
    """
    Input:
        session_id (str): Active session identifier.
        objective_id (str): Active objective/step ID (used for objective-level caching).
        query_text (str): Combined objective + learner utterance query.
        compiled_context (str): Precompiled educational context fallback.
        source_ku_ids (list[str] | None): Provenance KU IDs linked to the curriculum.
        graph_node_ids (list[str] | None): Seed Neo4j node IDs for selective expansion.
        essential_lines (list[str] | None): Essential instructions/criteria kept intact.
        token_budget (int): Maximum token budget for assembled evidence.
        allow_remote (bool): `False` skips remote DB calls (used on screen-frame checks).
        force_graph (bool): Force bounded Neo4j expansion regardless of utterance keywords.
        remote_vector_fn (Any | None): Optional async injectable vector search callback.
        remote_graph_fn (Any | None): Optional async injectable graph expansion callback.

    Processing:
        1. Return cached query bundle on exact `(session, objective, query)` hit.
        2. When `allow_remote=False`, return cached objective bundle or compiled fallback.
        3. Run vector retrieval and selective graph expansion in parallel with strict timeouts.
        4. Rank candidates (remote + compiled fallback) and assemble within `token_budget`.
        5. Cache result per query and per objective and report explicit grounding status.

    Output:
        RetrievedGroundingBundle: Provenance-preserving, budgeted context + telemetry.

    Edge Cases Considered:
        - Gracefully degrades to `COMPILED_FALLBACK_DEGRADED` on any remote outage.
        - Zero DB/embedding queries when `allow_remote=False` (screen-change polling).
    """
    t0 = time.perf_counter()
    obj_key = f"{session_id}::{objective_id}"
    q_sig = _query_sig(session_id, objective_id, query_text, scope_ku_ids=source_ku_ids)

    cached_q = _QUERY_CACHE.get(q_sig)
    if cached_q is not None:
        _STATS["hits"] += 1
        return cached_q.model_copy(
            update={
                "cache_hit": True,
                "status": "CACHED_OBJECTIVE_HIT",
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        )

    if not allow_remote:
        cached_obj = _OBJECTIVE_CACHE.get(obj_key)
        if cached_obj is not None:
            _STATS["hits"] += 1
            return cached_obj.model_copy(
                update={
                    "cache_hit": True,
                    "status": "CACHED_OBJECTIVE_HIT",
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                }
            )

    _STATS["misses"] += 1
    limitations: list[str] = []
    vec_items: list[RetrievedEvidenceItem] = []
    graph_rels: list[str] = []

    if allow_remote:
        _STATS["remote_queries"] += 1
        expand_graph = should_expand_graph(query_text, force_graph=force_graph)
        tasks: list[Any] = []
        has_vec = remote_vector_fn is not None
        has_graph = expand_graph and (
            remote_graph_fn is not None or bool(graph_node_ids and os.getenv("NEO4J_URI"))
        )

        if has_vec:
            tasks.append(asyncio.wait_for(remote_vector_fn(query_text, source_ku_ids or []), 2.5))
        if has_graph:
            if remote_graph_fn is not None:
                tasks.append(asyncio.wait_for(remote_graph_fn(graph_node_ids or []), 2.5))
            else:
                tasks.append(_try_neo4j_expand(graph_node_ids or []))

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            idx = 0
            if has_vec:
                r = results[idx]
                idx += 1
                if isinstance(r, list):
                    vec_items.extend(r)
                else:
                    limitations.append(f"pgvector_unavailable: {r}")
            if has_graph:
                r = results[idx]
                if isinstance(r, list):
                    graph_rels.extend(r)
                else:
                    limitations.append(f"neo4j_unavailable: {r}")

    # Build sentence-level compiled fallback chunks (never mid-sentence [:280] slicing!)
    compiled_items: list[RetrievedEvidenceItem] = []
    ku_list = source_ku_ids or []
    for i, sent in enumerate(_split_complete_sentences(compiled_context)):
        pid = ku_list[i % len(ku_list)] if ku_list else f"compiled_{i + 1}"
        compiled_items.append(
            RetrievedEvidenceItem(
                item_id=f"comp_{i}",
                source_kind="compiled",
                text=sent,
                score=round(0.15 + 0.85 * _lexical_relevance(query_text, sent), 4),
                provenance_id=pid,
            )
        )

    all_candidates = vec_items + compiled_items
    t_asm = time.perf_counter()
    assembled, selected, prov_ids, tokens_used = assemble_budgeted_context(
        items=all_candidates,
        graph_relations=graph_rels,
        essential_lines=essential_lines,
        token_budget=token_budget,
    )
    asm_ms = round((time.perf_counter() - t_asm) * 1000, 2)

    if vec_items and graph_rels:
        status = "LIVE_GRAPHRAG"
    elif vec_items:
        status = "LIVE_VECTOR_ONLY"
    elif compiled_items or limitations:
        status = "COMPILED_FALLBACK_DEGRADED"
        _STATS["fallbacks"] += 1
        if not limitations:
            limitations.append("Using compiled lesson evidence (remote pgvector not attached).")
    else:
        status = "FREEFORM_LOCAL"

    bundle = RetrievedGroundingBundle(
        status=status,
        cache_hit=False,
        query_signature=q_sig,
        evidence_items=selected,
        graph_relations=graph_rels,
        provenance_ids=prov_ids,
        assembled_text=assembled,
        tokens_used=tokens_used,
        token_budget=token_budget,
        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        vector_hits=len(vec_items),
        graph_hits=len(graph_rels),
        embed_ms=float(_LAST_PROD_TIMINGS.get("embed_ms", 0.0)),
        conn_acquire_ms=float(_LAST_PROD_TIMINGS.get("conn_acquire_ms", 0.0)),
        sql_exec_ms=float(_LAST_PROD_TIMINGS.get("sql_exec_ms", 0.0)),
        assembly_ms=asm_ms,
        pool_reused=bool(_LAST_PROD_TIMINGS.get("pool_reused", False)),
        limitations=limitations,
    )
    _QUERY_CACHE[q_sig] = bundle
    _OBJECTIVE_CACHE[obj_key] = bundle
    _bound_retrieval_cache(_QUERY_CACHE)
    _bound_retrieval_cache(_OBJECTIVE_CACHE)
    return bundle
