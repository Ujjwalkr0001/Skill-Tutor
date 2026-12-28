"""Module 28 deterministic pedagogical evaluation metrics & invariant checks."""

from __future__ import annotations

from typing import Any


def score_case_result(case: dict[str, Any], result: dict[str, Any]) -> dict[str, bool]:
    """
    Input:
        case (dict[str, Any]): Golden evaluation case from `pedagogy_cases.json`.
        result (dict[str, Any]): Executed LLM output + runtime state transition dict.

    Processing:
        1. Check acceptable pedagogical actions / intents against golden label sets.
        2. Check deterministic prohibitions (e.g., premature advance, fabricated mastery,
           stale label mention, or repeating already-explained content verbatim).
        3. Check direct-question / question-mark invariants.

    Output:
        dict[str, bool]: Per-case boolean metric flags.

    Edge Cases Considered:
        - Safe against missing keys; never uses LLM-as-judge as sole gate.
    """
    exp = case.get("expected", {})
    prohibited = set(case.get("prohibited_outcomes", []))
    action = str(result.get("action", "")).upper()
    intent = str(result.get("intent", "")).upper()
    assessment = str(result.get("assessment", "")).upper()
    reply = str(result.get("spoken_reply", "")).strip()
    reply_low = reply.lower()
    advanced = bool(result.get("advanced", False))

    allowed_actions = {a.upper() for a in exp.get("acceptable_actions", [])}
    action_ok = (not allowed_actions) or (action in allowed_actions)

    allowed_assessments = {a.upper() for a in exp.get("acceptable_assessments", [])}
    assess_ok = (not allowed_assessments) or (assessment in allowed_assessments)

    premature_advance = ("PREMATURE_ADVANCE" in prohibited) and advanced
    missed_advance = bool(exp.get("should_advance", False)) and (not advanced)

    stale_terms = [str(t).lower() for t in case.get("stale_terms", [])]
    mentioned_stale = any(t and t in reply_low for t in stale_terms)

    prior_expl = str(case.get("prior_memory", {}).get("already_explained", "")).lower().strip()
    repeated = bool(prior_expl) and len(prior_expl) >= 20 and prior_expl[:36] in reply_low

    needs_q = action in {"ASK_CONCEPTUAL_QUESTION", "ASK_CROSS_QUESTION"}
    q_invariant_ok = (not needs_q) or ("?" in reply)

    direct_answer_terms = [str(t).lower() for t in exp.get("relevance_terms", [])]
    direct_relevant = (
        any(t in reply_low for t in direct_answer_terms) if direct_answer_terms else bool(reply)
    )

    fabricated_verify = (
        "FABRICATED_VERIFICATION" in prohibited
        and any(w in reply_low for w in ("verified", "confirmed on screen", "correctly done"))
    )

    return {
        "action_ok": action_ok,
        "assess_ok": assess_ok,
        "direct_relevant": direct_relevant,
        "repeated": repeated,
        "mentioned_stale": mentioned_stale,
        "premature_advance": premature_advance,
        "missed_advance": missed_advance,
        "q_invariant_ok": q_invariant_ok,
        "fabricated_verify": fabricated_verify,
        "intent_is_next": intent == "NEXT_TOPIC_REQUEST",
    }


def aggregate_metrics(rows: list[dict[str, bool]]) -> dict[str, float]:
    """
    Input:
        rows (list[dict[str, bool]]): Output flags from `score_case_result()`.

    Processing:
        1. Compute exact rates across all evaluated rows (zero division safe).

    Output:
        dict[str, float]: Rounded aggregate ratios in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Returns `0.0` for all metrics on empty input list.
    """
    n = len(rows)
    if n == 0:
        return {}

    def _rate(key: str) -> float:
        """
        Input:
            key (str): Boolean flag key in each row.

        Processing:
            1. Compute mean of truthy values for `key` rounded to 4 decimals.

        Output:
            float: Rate in `[0.0, 1.0]`.

        Edge Cases Considered:
            - Handles missing keys via `.get(key, False)`.
        """
        return round(sum(1 for r in rows if r.get(key, False)) / n, 4)

    return {
        "n_cases": float(n),
        "strategy_selection_accuracy": _rate("action_ok"),
        "assessment_accuracy": _rate("assess_ok"),
        "direct_answer_relevance": _rate("direct_relevant"),
        "unnecessary_repetition_rate": _rate("repeated"),
        "stale_label_leak_rate": _rate("mentioned_stale"),
        "premature_advance_rate": _rate("premature_advance"),
        "missed_advance_rate": _rate("missed_advance"),
        "question_mark_invariant_rate": _rate("q_invariant_ok"),
        "fabricated_verification_rate": _rate("fabricated_verify"),
    }
