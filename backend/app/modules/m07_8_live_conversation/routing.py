"""Optional low-latency decision routing and feature flags."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from backend.app.core.config import AppSettings

PRISM_ENDPOINT = "https://api.sarvam.ai/v2/systemone"
PRISM_MODEL = "sarvam-prism"
ROUTE_LABELS = ("YES", "NO", "ANNOTATE", "DOUBT", "OTHER")


def feature_enabled(name: str, default: bool = False) -> bool:
    value = os.getenv(name, "true" if default else "false").strip().lower()
    return value in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class PrismDecision:
    label: str
    probability: float
    confidence: float
    probabilities: dict[str, float]
    latency_ms: float


async def classify_reply(
    settings: AppSettings,
    tutor_question: str,
    learner_reply: str,
    timeout_seconds: float = 4.0,
) -> PrismDecision:
    """Classify a learner reply with the documented Prism Decisions API."""
    if settings.sarvam_api_key is None:
        raise RuntimeError("Sarvam credentials are not configured")
    state = {"question": tutor_question.strip(), "reply": learner_reply.strip()}
    criteria = {
        "YES": "The learner confirms understanding or reports completing the requested action.",
        "NO": "The learner indicates they did not understand, did not complete, or the action failed.",
        "ANNOTATE": "The learner needs the target on the current screen pointed out or highlighted.",
        "DOUBT": "The learner asks a substantive question requiring a grounded explanation.",
        "OTHER": "The reply does not reliably fit the other four categories.",
    }
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        response = await client.post(
            PRISM_ENDPOINT,
            headers={"api-subscription-key": settings.sarvam_api_key.get_secret_value()},
            json={
                "model": PRISM_MODEL,
                "state": state,
                "questions": {
                    "reply_route": {"type": "choice", "criteria": criteria}
                },
            },
        )
    response.raise_for_status()
    answer: dict[str, Any] = response.json()["answers"]["reply_route"]
    probabilities = {
        str(key): float(value) for key, value in answer.get("probabilities", {}).items()
    }
    label = str(answer.get("choice", "OTHER")).upper()
    if label not in ROUTE_LABELS:
        label = "OTHER"
    probability = probabilities.get(label, 0.0)
    return PrismDecision(
        label=label,
        probability=probability,
        confidence=float(answer.get("confidence", 0.0)),
        probabilities=probabilities,
        latency_ms=round((time.perf_counter() - t0) * 1000, 1),
    )
