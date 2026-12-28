"""Module 27: Structured teaching memory, pending-question lifecycle & durable Neon sync."""

from __future__ import annotations

import json
import os
import time
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MemoryDeliveryStatus(StrEnum):
    """Distinguishes generated explanations from actually delivered playback."""

    GENERATED = "GENERATED"
    TRANSMITTED = "TRANSMITTED"
    PLAYBACK_STARTED = "PLAYBACK_STARTED"
    PLAYBACK_COMPLETED = "PLAYBACK_COMPLETED"
    INTERRUPTED = "INTERRUPTED"


class ConceptMemoryState(StrEnum):
    """Separates tutor explanations from demonstrated learner understanding."""

    EXPLAINED = "EXPLAINED"
    ATTEMPTED = "ATTEMPTED"
    UNDERSTOOD = "UNDERSTOOD"
    VERIFIED = "VERIFIED"


class PendingQuestionStatus(StrEnum):
    """Lifecycle status of a tutor question kept independent of transient runtime state."""

    OPEN = "OPEN"
    PARTIALLY_ANSWERED = "PARTIALLY_ANSWERED"
    CLARIFIED = "CLARIFIED"
    RESOLVED = "RESOLVED"
    SUSPENDED = "SUSPENDED"


class PendingQuestionRecord(BaseModel):
    """Structured pending question preserved across state transitions and interruptions."""

    question_id: str
    objective_id: str
    question_text: str
    expected_evidence: str = "Relevant verbal explanation or observed screen action"
    status: PendingQuestionStatus = PendingQuestionStatus.OPEN
    asked_at: float = Field(default_factory=time.time)
    resolved_at: float | None = None
    learner_answers: list[str] = Field(default_factory=list)


class ConversationEvent(BaseModel):
    """Idempotent, ordered conversational event preserving full semantic content."""

    event_id: str
    session_id: str
    learner_id: str = "default_learner"
    target_skill: str = "general"
    turn_seq: int = 0
    role: str = "learner"
    text: str
    delivery_status: MemoryDeliveryStatus = MemoryDeliveryStatus.GENERATED
    objective_id: str = ""
    observed_summary: str | None = None
    created_at: float = Field(default_factory=time.time)


class ConceptEvidenceRecord(BaseModel):
    """Tracks per-concept state without conflating explanation with mastery."""

    concept_key: str
    objective_id: str
    state: ConceptMemoryState = ConceptMemoryState.EXPLAINED
    evidence_notes: list[str] = Field(default_factory=list)
    updated_at: float = Field(default_factory=time.time)


def _approx_tokens(text: str) -> int:
    """
    Input:
        text (str): Arbitrary Unicode text segment.

    Processing:
        1. Estimate token count conservatively (~4 characters per token, minimum 1).

    Output:
        int: Approximate token count.

    Edge Cases Considered:
        - Returns 0 for empty/whitespace-only strings.
    """
    clean = text.strip()
    if not clean:
        return 0
    return max(1, (len(clean) + 3) // 4)


def assemble_memory_context(
    pending_questions: list[PendingQuestionRecord],
    concept_memory: dict[str, ConceptEvidenceRecord],
    conversation_events: list[ConversationEvent],
    legacy_history: list[dict[str, str]],
    token_budget: int = 320,
) -> dict[str, str]:
    """
    Input:
        pending_questions (list[PendingQuestionRecord]): Tracked tutor questions.
        concept_memory (dict[str, ConceptEvidenceRecord]): Per-concept evidence states.
        conversation_events (list[ConversationEvent]): Full structured event log.
        legacy_history (list[dict[str, str]]): Backward-compatible rolling turn dicts.
        token_budget (int): Soft token budget for historical/recent memory blocks.

    Processing:
        1. Always keep unresolved pending questions (`OPEN`, `PARTIALLY_ANSWERED`,
           `CLARIFIED`) regardless of runtime `TeachingState`.
        2. Select complete semantic units in strict priority order:
           (a) unresolved questions, (b) delivered/interrupted explanations,
           (c) recent full conversation turns (zero arbitrary mid-sentence slicing).

    Output:
        dict[str, str]: Keys `pending_q`, `delivered_explanations`, `recent_turns`,
            `concept_evidence`, and `approx_tokens`.

    Edge Cases Considered:
        - Never cuts a sentence or question mid-word.
        - Falls back gracefully to `legacy_history` when `conversation_events` is empty.
    """
    used = 0
    open_qs = [
        q
        for q in pending_questions
        if q.status
        in {
            PendingQuestionStatus.OPEN,
            PendingQuestionStatus.PARTIALLY_ANSWERED,
            PendingQuestionStatus.CLARIFIED,
        }
    ]
    pq_lines: list[str] = []
    for q in open_qs[-2:]:
        line = f"[{q.status.value}] {q.question_text.strip()}"
        if q.learner_answers:
            line += f" (partial: {q.learner_answers[-1].strip()})"
        pq_lines.append(line)
        used += _approx_tokens(line)

    concept_lines: list[str] = []
    for rec in list(concept_memory.values())[-5:]:
        c_line = f"{rec.concept_key}={rec.state.value}"
        t_cost = _approx_tokens(c_line)
        if used + t_cost <= token_budget:
            concept_lines.append(c_line)
            used += t_cost

    delivered_lines: list[str] = []
    tutor_evs = [e for e in conversation_events if e.role == "tutor" and e.text.strip()]
    for ev in reversed(tutor_evs[-6:]):
        tag = "interrupted" if ev.delivery_status == MemoryDeliveryStatus.INTERRUPTED else "sent"
        line = f"({tag}) {ev.text.strip()}"
        t_cost = _approx_tokens(line)
        if used + t_cost <= token_budget or not delivered_lines:
            delivered_lines.append(line)
            used += t_cost
    delivered_lines.reverse()

    recent_lines: list[str] = []
    if conversation_events:
        for ev in reversed(conversation_events[-10:]):
            prefix = "L" if ev.role == "learner" else "T"
            line = f"{prefix}:{ev.text.strip()}"
            t_cost = _approx_tokens(line)
            if used + t_cost <= token_budget + 120 or len(recent_lines) < 2:
                recent_lines.append(line)
                used += t_cost
        recent_lines.reverse()
    else:
        for item in legacy_history[-4:]:
            line = f"L:{item.get('learner', '').strip()} -> T:{item.get('tutor', '').strip()}"
            if line != "L: -> T:":
                recent_lines.append(line)
                used += _approx_tokens(line)

    return {
        "pending_q": " | ".join(pq_lines) if pq_lines else "None",
        "concept_evidence": ", ".join(concept_lines) if concept_lines else "None yet",
        "delivered_explanations": " | ".join(delivered_lines) if delivered_lines else "None yet",
        "recent_turns": "; ".join(recent_lines) if recent_lines else "Session just started",
        "approx_tokens": str(used),
    }


def is_durable_memory_enabled() -> bool:
    """
    Input:
        None.

    Processing:
        1. Read `M27_DURABLE_SESSION_MEMORY_ENABLED` env flag (default `true`).

    Output:
        bool: `True` when durable Neon session persistence is enabled.

    Edge Cases Considered:
        - Allows instant rollback via `M27_DURABLE_SESSION_MEMORY_ENABLED=false`.
    """
    return os.getenv("M27_DURABLE_SESSION_MEMORY_ENABLED", "true").lower() != "false"


class NeonSessionStore:
    """Write-through teaching session store reusing NeonCurriculumStore's shared asyncpg pool."""

    def __init__(self, curriculum_store: Any) -> None:
        """
        Input:
            curriculum_store (NeonCurriculumStore): Existing pooled Neon store instance.

        Processing:
            1. Keep a reference to the shared pooled store (zero duplicate connection pools).

        Output:
            None.

        Edge Cases Considered:
            - Tracks schema initialization state to avoid repeated DDL round-trips.
        """
        self._store = curriculum_store
        self._schema_ready = False

    async def ensure_schema(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Create additive idempotent tables `m27_teaching_sessions` and
               `m27_session_events` using the shared pool.

        Output:
            None.

        Edge Cases Considered:
            - No-op once initialized in the current process lifetime.
        """
        if self._schema_ready:
            return
        async with self._store._acquire_conn() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m27_teaching_sessions (
                    session_id TEXT PRIMARY KEY,
                    learner_id TEXT NOT NULL,
                    target_skill TEXT NOT NULL,
                    curriculum_id TEXT NOT NULL,
                    curriculum_version INTEGER NOT NULL DEFAULT 1,
                    state_version INTEGER NOT NULL DEFAULT 1,
                    session_json JSONB NOT NULL,
                    updated_at DOUBLE PRECISION NOT NULL
                );
                CREATE TABLE IF NOT EXISTS m27_session_events (
                    event_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    learner_id TEXT NOT NULL,
                    target_skill TEXT NOT NULL,
                    turn_seq INTEGER NOT NULL DEFAULT 0,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    delivery_status TEXT NOT NULL,
                    objective_id TEXT NOT NULL DEFAULT '',
                    observed_summary TEXT,
                    created_at DOUBLE PRECISION NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_m27_events_session_seq
                    ON m27_session_events (session_id, turn_seq, created_at);
                """
            )
        self._schema_ready = True

    async def save_session(self, session_dict: dict[str, Any]) -> bool:
        """
        Input:
            session_dict (dict[str, Any]): Serialized `TeachingSession.model_dump()`.

        Processing:
            1. Upsert session JSONB with optimistic concurrency guard
               (`EXCLUDED.state_version >= m27_teaching_sessions.state_version`).

        Output:
            bool: `True` if written (or newer version accepted); `False` if stale write ignored.

        Edge Cases Considered:
            - Preserves strict learner/skill scoping columns alongside full JSON snapshot.
        """
        await self.ensure_schema()
        ctx = session_dict.get("compiled_lesson_context") or {}
        async with self._store._acquire_conn() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO m27_teaching_sessions (
                    session_id, learner_id, target_skill, curriculum_id,
                    curriculum_version, state_version, session_json, updated_at
                ) VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8)
                ON CONFLICT (session_id) DO UPDATE SET
                    state_version = EXCLUDED.state_version,
                    session_json = EXCLUDED.session_json,
                    updated_at = EXCLUDED.updated_at
                WHERE EXCLUDED.state_version >= m27_teaching_sessions.state_version
                RETURNING session_id
                """,
                str(session_dict["session_id"]),
                str(session_dict.get("learner_id", "default_learner")),
                str(ctx.get("target_skill", "general")),
                str(session_dict.get("curriculum_id", "")),
                int(session_dict.get("curriculum_version", 1)),
                int(session_dict.get("state_version", 1)),
                json.dumps(session_dict, ensure_ascii=False),
                time.time(),
            )
        return row is not None

    async def load_session(
        self,
        session_id: str,
        learner_id: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Input:
            session_id (str): Session identifier to recover after restart.
            learner_id (str | None): Optional learner ownership filter.

        Processing:
            1. Fetch session JSONB by `session_id` (and `learner_id` when supplied).

        Output:
            dict[str, Any] | None: Parsed session dictionary or `None` if absent/unauthorized.

        Edge Cases Considered:
            - Prevents cross-learner session recovery when `learner_id` is passed.
        """
        await self.ensure_schema()
        async with self._store._acquire_conn() as conn:
            if learner_id:
                row = await conn.fetchrow(
                    """
                    SELECT session_json FROM m27_teaching_sessions
                    WHERE session_id = $1 AND learner_id = $2
                    """,
                    session_id,
                    learner_id,
                )
            else:
                row = await conn.fetchrow(
                    "SELECT session_json FROM m27_teaching_sessions WHERE session_id = $1",
                    session_id,
                )
        if row is None:
            return None
        raw = row["session_json"]
        return json.loads(raw) if isinstance(raw, str) else dict(raw)

    async def append_event(self, event: ConversationEvent) -> bool:
        """
        Input:
            event (ConversationEvent): Structured conversational event with unique `event_id`.

        Processing:
            1. Insert idempotently via `ON CONFLICT (event_id) DO NOTHING`.

        Output:
            bool: `True` if inserted; `False` if duplicate event was safely ignored.

        Edge Cases Considered:
            - Zero duplicate rows on retries or concurrent submissions.
        """
        await self.ensure_schema()
        async with self._store._acquire_conn() as conn:
            res = await conn.execute(
                """
                INSERT INTO m27_session_events (
                    event_id, session_id, learner_id, target_skill, turn_seq,
                    role, text, delivery_status, objective_id, observed_summary, created_at
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (event_id) DO NOTHING
                """,
                event.event_id,
                event.session_id,
                event.learner_id,
                event.target_skill,
                event.turn_seq,
                event.role,
                event.text,
                event.delivery_status.value,
                event.objective_id,
                event.observed_summary,
                event.created_at,
            )
        return str(res).endswith("1")

    async def update_event_delivery(
        self,
        event_id: str,
        status: MemoryDeliveryStatus,
    ) -> bool:
        """
        Input:
            event_id (str): Target tutor event identifier.
            status (MemoryDeliveryStatus): Updated playback acknowledgement status.

        Processing:
            1. Update `delivery_status` for the matching event ID.

        Output:
            bool: `True` if an event row was updated; `False` otherwise.

        Edge Cases Considered:
            - Safe no-op if `event_id` does not exist in DB yet.
        """
        await self.ensure_schema()
        async with self._store._acquire_conn() as conn:
            res = await conn.execute(
                "UPDATE m27_session_events SET delivery_status = $2 WHERE event_id = $1",
                event_id,
                status.value,
            )
        return str(res).endswith("1")

    async def list_events(
        self,
        session_id: str,
        learner_id: str | None = None,
        target_skill: str | None = None,
        limit: int = 50,
    ) -> list[ConversationEvent]:
        """
        Input:
            session_id (str): Session identifier.
            learner_id (str | None): Optional learner isolation filter.
            target_skill (str | None): Optional skill isolation filter.
            limit (int): Maximum ordered events to return.

        Processing:
            1. Query events ordered by `(turn_seq ASC, created_at ASC)` with optional scoping.

        Output:
            list[ConversationEvent]: Ordered structured events.

        Edge Cases Considered:
            - Guarantees cross-learner and cross-skill isolation when filters are supplied.
        """
        await self.ensure_schema()
        clauses = ["session_id = $1"]
        params: list[Any] = [session_id]
        if learner_id:
            params.append(learner_id)
            clauses.append(f"learner_id = ${len(params)}")
        if target_skill:
            params.append(target_skill)
            clauses.append(f"target_skill = ${len(params)}")
        params.append(max(1, min(200, int(limit))))
        sql = (
            "SELECT event_id, session_id, learner_id, target_skill, turn_seq, role, text, "
            "delivery_status, objective_id, observed_summary, created_at "
            f"FROM m27_session_events WHERE {' AND '.join(clauses)} "
            f"ORDER BY turn_seq ASC, created_at ASC LIMIT ${len(params)}"
        )
        async with self._store._acquire_conn() as conn:
            rows = await conn.fetch(sql, *params)
        return [
            ConversationEvent(
                event_id=r["event_id"],
                session_id=r["session_id"],
                learner_id=r["learner_id"],
                target_skill=r["target_skill"],
                turn_seq=r["turn_seq"],
                role=r["role"],
                text=r["text"],
                delivery_status=MemoryDeliveryStatus(r["delivery_status"]),
                objective_id=r["objective_id"],
                observed_summary=r["observed_summary"],
                created_at=r["created_at"],
            )
            for r in rows
        ]
