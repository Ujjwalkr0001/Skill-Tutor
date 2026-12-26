"""In-memory real-time activity tracker for Sarvam AI & perception calls."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from backend.app.modules.m07_5_demo.schemas import ActivityStatus, ProviderActivity


class ActivityTracker:
    """Stores recent real provider invocations with measured latencies per session."""

    def __init__(self, max_entries: int = 30) -> None:
        """
        Input:
            max_entries (int):
                Maximum number of recent activity records retained in memory.

        Processing:
            1. Initialize bounded list and session map.

        Output:
            None: Initializes ActivityTracker.

        Edge Cases Considered:
            - Bounds memory usage automatically during long auto-observation sessions.
        """
        self._max_entries = max(5, max_entries)
        self._entries: dict[str, list[ProviderActivity]] = {}

    def record(
        self,
        session_id: str,
        provider_name: str,
        product_name: str,
        model_identifier: str,
        operation: str,
        status: ActivityStatus,
        latency_ms: float | None = None,
        language: str | None = None,
        output_preview: str = "",
        error_code: str | None = None,
    ) -> ProviderActivity:
        """
        Input:
            session_id (str):
                Owning demo session ID.
            provider_name (str):
                Provider vendor label (e.g., `Sarvam AI`).
            product_name (str):
                Specific product name (e.g., `Bulbul TTS`, `Saaras STT`, `Sarvam LLM`).
            model_identifier (str):
                Verified model ID (e.g., `bulbul:v3`, `saaras:v4`, `sarvam-105b-conversations`).
            operation (str):
                Action executed (e.g., `SYNTHESIZE_CORRECTIVE_FEEDBACK`).
            status (ActivityStatus):
                Actual outcome status (never fabricated).
            latency_ms (float | None):
                Measured wall-clock latency in milliseconds.
            language (str | None):
                BCP-47 language code used for the call.
            output_preview (str):
                Short safe preview of the output.
            error_code (str | None):
                Optional error code if the call failed.

        Processing:
            1. Create a `ProviderActivity` record timestamped in UTC.
            2. Append to session bucket and trim to `self._max_entries`.

        Output:
            ProviderActivity:
                Recorded activity entry.

        Edge Cases Considered:
            - Truncates `output_preview` to 160 chars so UI stays compact and clean.
        """
        entry = ProviderActivity(
            activity_id=f"act_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            provider_name=provider_name,
            product_name=product_name,
            model_identifier=model_identifier,
            operation=operation,
            status=status,
            completed_at=datetime.now(UTC) if status != ActivityStatus.PROCESSING else None,
            latency_ms=round(latency_ms, 1) if latency_ms is not None else None,
            language=language,
            output_preview=output_preview[:160],
            error_code=error_code,
        )
        bucket = self._entries.setdefault(session_id, [])
        bucket.insert(0, entry)
        del bucket[self._max_entries :]
        return entry

    def list_recent(self, session_id: str) -> list[ProviderActivity]:
        """
        Input:
            session_id (str):
                Demo session identifier.

        Processing:
            1. Return newest-first copy of recorded activities for `session_id`.

        Output:
            list[ProviderActivity]:
                Recorded provider activity items.

        Edge Cases Considered:
            - Returns `[]` cleanly for new or reset sessions.
        """
        return list(self._entries.get(session_id, []))

    def latest_by_product(
        self,
        session_id: str,
        configured: bool,
    ) -> dict[str, ProviderActivity]:
        """
        Input:
            session_id (str):
                Demo session identifier.
            configured (bool):
                Whether `SARVAM_API_KEY` is configured in the backend.

        Processing:
            1. Return the latest recorded activity for each Sarvam product.
            2. Mark products with no calls yet as `READY` (if configured) or `NOT_CONFIGURED`.

        Output:
            dict[str, ProviderActivity]:
                Mapping of product key (`saaras`, `llm`, `bulbul`) to latest activity.

        Edge Cases Considered:
            - Never emits fake `COMPLETED` statuses for uncalled or unconfigured products.
        """
        defaults = {
            "saaras": ("Saaras STT", "saaras:v4", "TRANSCRIBE_QUESTION"),
            "llm": ("Sarvam LLM", "sarvam-105b-conversations", "TUTOR_REASONING"),
            "bulbul": ("Bulbul TTS", "bulbul:v3", "SYNTHESIZE_SPEECH"),
        }
        result: dict[str, ProviderActivity] = {}
        history = self._entries.get(session_id, [])
        for key, (prod_name, model_id, op) in defaults.items():
            match = next((e for e in history if e.product_name == prod_name), None)
            if match is not None:
                result[key] = match
            else:
                result[key] = ProviderActivity(
                    activity_id=f"init_{key}",
                    session_id=session_id,
                    provider_name="Sarvam AI",
                    product_name=prod_name,
                    model_identifier=model_id,
                    operation=op,
                    status=ActivityStatus.READY if configured else ActivityStatus.NOT_CONFIGURED,
                )
        return result

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Session whose activity log should be cleared.

        Processing:
            1. Remove session bucket if present.

        Output:
            None.

        Edge Cases Considered:
            - Safe no-op for unknown session IDs.
        """
        self._entries.pop(session_id, None)
