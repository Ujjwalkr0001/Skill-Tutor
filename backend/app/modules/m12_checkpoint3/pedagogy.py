"""Structured pedagogical decisions, learner understanding states, and single-call parser."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PedagogicalAction(StrEnum):
    """Dynamic teaching actions chosen by the conversational tutor each turn."""

    INTRODUCE_TOPIC = "INTRODUCE_TOPIC"
    EXPLAIN_CONCEPT = "EXPLAIN_CONCEPT"
    PROVIDE_EXAMPLE = "PROVIDE_EXAMPLE"
    DEMONSTRATE_ACTION = "DEMONSTRATE_ACTION"
    ANNOTATE_TARGET = "ANNOTATE_TARGET"
    ASSIGN_PRACTICAL_TASK = "ASSIGN_PRACTICAL_TASK"
    ASK_CONCEPTUAL_QUESTION = "ASK_CONCEPTUAL_QUESTION"
    ASK_CROSS_QUESTION = "ASK_CROSS_QUESTION"
    ASK_CLARIFYING_QUESTION = "ASK_CLARIFYING_QUESTION"
    WAIT_FOR_RESPONSE = "WAIT_FOR_RESPONSE"
    WAIT_FOR_ACTION = "WAIT_FOR_ACTION"
    OBSERVE_PERFORMANCE = "OBSERVE_PERFORMANCE"
    VERIFY_UNDERSTANDING = "VERIFY_UNDERSTANDING"
    PROVIDE_HINT = "PROVIDE_HINT"
    CORRECT_MISTAKE = "CORRECT_MISTAKE"
    REEXPLAIN_DIFFERENTLY = "REEXPLAIN_DIFFERENTLY"
    REVISIT_PREREQUISITE = "REVISIT_PREREQUISITE"
    SUMMARIZE_TOPIC = "SUMMARIZE_TOPIC"
    ADVANCE_OBJECTIVE = "ADVANCE_OBJECTIVE"
    ADVANCE_LESSON = "ADVANCE_LESSON"
    ADVANCE_MODULE = "ADVANCE_MODULE"
    COMPLETE_SESSION = "COMPLETE_SESSION"


class LearnerIntent(StrEnum):
    """Classified purpose of a learner's utterance within the active teaching session."""

    CONCEPTUAL_ANSWER = "CONCEPTUAL_ANSWER"
    SPONTANEOUS_QUESTION = "SPONTANEOUS_QUESTION"
    CLARIFICATION_REQUEST = "CLARIFICATION_REQUEST"
    COMPLETION_REPORT = "COMPLETION_REPORT"
    CONFUSION = "CONFUSION"
    DEMO_REQUEST = "DEMO_REQUEST"
    REPEAT_REQUEST = "REPEAT_REQUEST"
    LANGUAGE_SWITCH = "LANGUAGE_SWITCH"
    INCORRECT_ATTEMPT = "INCORRECT_ATTEMPT"
    PAUSE_REQUEST = "PAUSE_REQUEST"
    RESUME_REQUEST = "RESUME_REQUEST"
    STOP_REQUEST = "STOP_REQUEST"
    TOPIC_CHANGE = "TOPIC_CHANGE"
    NEXT_TOPIC_REQUEST = "NEXT_TOPIC_REQUEST"
    UNKNOWN = "UNKNOWN"


class UnderstandingStatus(StrEnum):
    """Evidence-backed competency understanding status (never fabricated scores)."""

    NOT_ASSESSED = "NOT_ASSESSED"
    NEEDS_EXPLANATION = "NEEDS_EXPLANATION"
    PARTIALLY_UNDERSTOOD = "PARTIALLY_UNDERSTOOD"
    UNDERSTOOD_WITH_ASSISTANCE = "UNDERSTOOD_WITH_ASSISTANCE"
    INDEPENDENTLY_DEMONSTRATED = "INDEPENDENTLY_DEMONSTRATED"
    NEEDS_REVISION = "NEEDS_REVISION"
    UNVERIFIABLE = "UNVERIFIABLE"


class CompetencyAssessment(BaseModel):
    """Per-objective learner understanding tracker maintained by TeachingSessionManager."""

    objective_id: str
    objective_title: str
    assessment_attempts: int = 0
    conceptual_evidence: list[str] = Field(default_factory=list)
    practical_evidence: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    hints_used: int = 0
    repeated_mistakes: int = 0
    independent_successes: int = 0
    strategies_tried: list[str] = Field(default_factory=list)
    status: UnderstandingStatus = UnderstandingStatus.NOT_ASSESSED


MAX_AUTO_STEPS = 3


class NextTurnMode(StrEnum):
    """Per-step turn-flow directive emitted by the conversational tutor."""

    CONTINUE = "CONTINUE"
    WAIT_ACTION = "WAIT_ACTION"
    WAIT_ANSWER = "WAIT_ANSWER"


class TutorStep(BaseModel):
    """Single short conversational teaching step with its own annotations."""

    say: str
    selected_boxes: list[dict[str, Any]] = Field(default_factory=list)
    snap_status: str = "MISS"
    next_mode: NextTurnMode = NextTurnMode.WAIT_ANSWER


class PedagogicalDecision(BaseModel):
    """Validated single-turn pedagogical decision returned alongside the spoken reply."""

    action: PedagogicalAction = PedagogicalAction.EXPLAIN_CONCEPT
    intent: LearnerIntent = LearnerIntent.UNKNOWN
    assessment_status: UnderstandingStatus = UnderstandingStatus.NOT_ASSESSED
    rationale: str = ""
    next_mode: NextTurnMode = NextTurnMode.WAIT_ANSWER
    spoken_reply: str = ""
    selected_boxes: list[dict[str, Any]] = Field(default_factory=list)
    snap_status: str = "MISS"
    raw_target_line: str = "NONE"
    steps: list[TutorStep] = Field(default_factory=list)
    reply_lang: str = "KEEP"  # BCP-47 code or "KEEP"
    reply_style: str = "KEEP"  # native | hinglish | english | codemix | KEEP
    language_lock: str = "KEEP"  # LOCK | UNLOCK | KEEP


_ACTION_SET = {a.value for a in PedagogicalAction}
_INTENT_SET = {i.value for i in LearnerIntent}
_STATUS_SET = {s.value for s in UnderstandingStatus}


def build_persistent_tutor_system_prompt(lang_instruction: str) -> str:
    """
    Input:
        lang_instruction (str): Dynamic language & script rule from `LanguageConfig`.

    Processing:
        1. Establish a persistent, proactive, adaptive human-teacher identity.
        2. Enforce single-call structured header lines (`INTENT`, `ACTION`, `ASSESSMENT`,
           `RATIONALE`, `TARGET`, `SAY`) so zero extra LLM calls are needed.

    Output:
        str: System prompt for the existing conversational reasoning call.

    Edge Cases Considered:
        - Keeps exact English UI labels while following the learner's chosen language.
        - Never exposes internal tags inside `SAY:` (TTS speaks ONLY `SAY:`).
    """
    return (
        "You are HunarVerse AI — a patient, proactive, adaptive human teacher (NOT a generic "
        "assistant or script reader). Teach concepts AND why they matter, not just button clicks. "
        "When you ask a conceptual/cross-question (never just 'Did you understand?') or assign "
        "a practical task, STOP and wait for the learner. Never treat a learner question, "
        "silence, or bare 'yes' as mastery. If the learner is confused or wrong, switch to a "
        "different strategy (analogy, simpler terms, example, hint, or prerequisite). "
        "Ground UI highlights strictly from the provided B<n> element IDs (NO coordinates).\n"
        f"Fallback language if REPLY_LANG is KEEP: {lang_instruction}\n"
        "IMPORTANT: The fallback language is ONLY for KEEP (e.g. 'ok', 'wrap text', or when "
        "locked). Whenever unlocked and the learner speaks a clear sentence in another language "
        "or style (English, Hinglish, Marathi, Gujarati, etc.), emit THAT new BCP-47 code and "
        "style on REPLY_LANG and write EVERY SAY line in THAT new language/style.\n"
        "Reply in plain lines (NO markdown, NO JSON). Emit REPLY_LANG FIRST before any "
        "STEP or SAY line:\n"
        "REPLY_LANG: <hi-IN|en-IN|gu-IN|mr-IN|bn-IN|ta-IN|te-IN|kn-IN|ml-IN|pa-IN|od-IN|KEEP> "
        "| STYLE: <native|hinglish|english|codemix|KEEP> | LOCK: <LOCK|UNLOCK|KEEP>\n"
        "Strict definitions:\n"
        "- LOCK: KEEP = normal turn; do NOT change whether language is locked.\n"
        "- LOCK: LOCK = ONLY when the learner explicitly asks to stay in / pin a specific "
        "language from now on (also set REPLY_LANG to that language and reply in it).\n"
        "- LOCK: UNLOCK = ONLY when the learner explicitly asks you to stop pinning and "
        "match their spoken language again (reply in the language of THAT utterance).\n"
        "- Short or ambiguous utterances (1-2 words, acknowledgements, or bare UI button "
        "names) are NOT evidence of a language switch regardless of stt_detected probability "
        "— ALWAYS emit REPLY_LANG: KEEP | STYLE: KEEP | LOCK: KEEP and stay in current.\n"
        "- When locked=True, keep replying in current even if the learner speaks another "
        "language, unless they explicitly ask to UNLOCK or LOCK a different language.\n"
        "- When locked=False and the learner clearly speaks a full sentence in a different "
        "language or style (Hinglish in -> Hinglish out; keep UI labels exact), switch "
        "REPLY_LANG and STYLE to match that utterance.\n"
        "Examples (general pattern for ANY language):\n"
        "- current=mr-IN, utterance has 1-2 words like 'ok' -> "
        "REPLY_LANG: KEEP | STYLE: KEEP | LOCK: KEEP\n"
        "- current=en-IN, learner asks to keep/pin a language X -> "
        "REPLY_LANG: <X> | STYLE: native | LOCK: LOCK\n"
        "- current=hi-IN, locked=True, learner asks a normal topic question in English "
        "(NOT asking to unlock) -> REPLY_LANG: KEEP | STYLE: KEEP | LOCK: KEEP\n"
        "- current=hi-IN, locked=True, learner asks to follow their language again -> "
        "REPLY_LANG: <utterance_lang> | STYLE: <style> | LOCK: UNLOCK\n"
        "INTENT: <CONCEPTUAL_ANSWER|SPONTANEOUS_QUESTION|CLARIFICATION_REQUEST|"
        "COMPLETION_REPORT|CONFUSION|DEMO_REQUEST|REPEAT_REQUEST|LANGUAGE_SWITCH|"
        "INCORRECT_ATTEMPT|PAUSE_REQUEST|RESUME_REQUEST|STOP_REQUEST|TOPIC_CHANGE|"
        "NEXT_TOPIC_REQUEST|UNKNOWN>\n"
        "ACTION: <INTRODUCE_TOPIC|EXPLAIN_CONCEPT|PROVIDE_EXAMPLE|DEMONSTRATE_ACTION|"
        "ANNOTATE_TARGET|ASSIGN_PRACTICAL_TASK|ASK_CONCEPTUAL_QUESTION|ASK_CROSS_QUESTION|"
        "ASK_CLARIFYING_QUESTION|WAIT_FOR_RESPONSE|WAIT_FOR_ACTION|OBSERVE_PERFORMANCE|"
        "VERIFY_UNDERSTANDING|PROVIDE_HINT|CORRECT_MISTAKE|REEXPLAIN_DIFFERENTLY|"
        "REVISIT_PREREQUISITE|SUMMARIZE_TOPIC|ADVANCE_OBJECTIVE|ADVANCE_LESSON|"
        "COMPLETE_SESSION>\n"
        "ASSESSMENT: <NOT_ASSESSED|NEEDS_EXPLANATION|PARTIALLY_UNDERSTOOD|"
        "UNDERSTOOD_WITH_ASSISTANCE|INDEPENDENTLY_DEMONSTRATED|NEEDS_REVISION|UNVERIFIABLE>\n"
        "RATIONALE: <1 short phrase why you chose this action>\n"
        "NEXT: <CONTINUE|WAIT_ACTION|WAIT_ANSWER> (applies ONCE after the final step — "
        "use WAIT_ACTION whenever you ask the learner to perform an action on screen "
        "such as clicking, opening, selecting, or typing so the app verifies the screen "
        "change automatically; use WAIT_ANSWER only when asking a verbal question or "
        "completing a conceptual explanation)\n"
        f"Then emit 1 to {MAX_AUTO_STEPS} short teaching steps that play continuously "
        f"(cap at {MAX_AUTO_STEPS} steps so you never lecture):\n"
        "STEP 1 | TARGET: <B<n>[,B<m>]|NONE> | SAY: <1 short natural spoken sentence>\n"
        "STEP 2 | TARGET: <B<n>[,B<m>]|NONE> | SAY: <1 short natural spoken sentence>\n"
        "Adapt pace, detail, simplicity, and examples from conversation history and learner level. "
        "Never mention tags or element IDs inside SAY."
    )


def _match_enum(raw_val: str, valid_set: set[str], default: str) -> str:
    """
    Input:
        raw_val (str): Raw token parsed from an LLM header line.
        valid_set (set[str]): Allowed uppercase enum strings.
        default (str): Safe fallback value if unrecognized.

    Processing:
        1. Normalize token and verify membership in `valid_set`.

    Output:
        str: Validated enum string.

    Edge Cases Considered:
        - Strips punctuation/whitespace cleanly; never raises on noisy LLM tokens.
    """
    cleaned = re.sub(r"[^A-Z_]", "", raw_val.strip().upper())
    return cleaned if cleaned in valid_set else default


def parse_pedagogical_output(
    raw_text: str, id_map: dict[str, dict[str, object]]
) -> PedagogicalDecision:
    """
    Input:
        raw_text (str): Raw plain-text response from the single Sarvam reasoning call.
        id_map (dict[str, dict[str, object]]): WinOCR word-box lookup keyed by `B<n>`.

    Processing:
        1. Extract `INTENT`, `ACTION`, `ASSESSMENT`, `RATIONALE`, `TARGET`, and `SAY`.
        2. Resolve `TARGET` IDs exclusively through existing `parse_id_selection_response()`
           (zero LLM coordinates ever).
        3. Ensure `spoken_reply` never contains control header tags (`ACTION:`, `INTENT:`, etc.).

    Output:
        PedagogicalDecision: Validated decision ready for `TeachingSessionManager` and TTS.

    Edge Cases Considered:
        - Handles partial 2-line fallback responses (`TARGET:` + `SAY:`) gracefully.
    """
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        parse_id_selection_response,
    )

    intent_s = LearnerIntent.UNKNOWN.value
    action_s = PedagogicalAction.EXPLAIN_CONCEPT.value
    status_s = UnderstandingStatus.NOT_ASSESSED.value
    rationale = ""
    target_line = "NONE"
    say_lines: list[str] = []

    reply_lang = "KEEP"
    reply_style = "KEEP"
    language_lock = "KEEP"
    _STYLE_SET = {"native", "hinglish", "english", "codemix", "KEEP"}
    _LOCK_SET = {"LOCK", "UNLOCK", "KEEP"}
    _NEXT_SET = {n.value for n in NextTurnMode}
    reply_next = NextTurnMode.WAIT_ANSWER.value
    parsed_steps: list[TutorStep] = []
    # Preferred format (NEXT once at reply level): STEP n | TARGET: ... | SAY: ...
    step_pat_v2 = re.compile(
        r"^STEP\s+\d+\s*\|\s*TARGET:\s*([^|]*?)\s*\|\s*SAY:\s*(.+)$",
        flags=re.IGNORECASE,
    )
    # Legacy fallback: STEP n | TARGET: ... | NEXT: ... | SAY: ...
    step_pat_v1 = re.compile(
        r"^STEP\s+\d+\s*\|\s*TARGET:\s*([^|]*?)\s*\|\s*NEXT:\s*([^|]*?)\s*\|\s*SAY:\s*(.+)$",
        flags=re.IGNORECASE,
    )

    for line in (raw_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        up = s.upper()
        if up.startswith("REPLY_LANG:"):
            parts = [p.strip() for p in s.split("|")]
            for p in parts:
                pup = p.upper()
                if pup.startswith("REPLY_LANG:"):
                    val = p.split(":", 1)[1].strip()
                    reply_lang = "KEEP" if val.upper() == "KEEP" else val
                elif pup.startswith("STYLE:"):
                    sval = p.split(":", 1)[1].strip().lower()
                    reply_style = sval if sval in _STYLE_SET else "KEEP"
                elif pup.startswith("LOCK:"):
                    lval = p.split(":", 1)[1].strip().upper()
                    language_lock = lval if lval in _LOCK_SET else "KEEP"
            continue
        if up.startswith("NEXT:"):
            reply_next = _match_enum(s.split(":", 1)[1], _NEXT_SET, reply_next)
            continue
        sm1 = step_pat_v1.match(s)
        sm2 = None if sm1 else step_pat_v2.match(s)
        if (sm1 or sm2) and len(parsed_steps) < MAX_AUTO_STEPS:
            if sm1:
                t_raw, n_raw, say_raw = (
                    sm1.group(1).strip(),
                    sm1.group(2).strip(),
                    sm1.group(3).strip(),
                )
                reply_next = _match_enum(n_raw, _NEXT_SET, reply_next)
            else:
                assert sm2 is not None
                t_raw, say_raw = sm2.group(1).strip(), sm2.group(2).strip()
            for tok in _ACTION_SET | _INTENT_SET | _STATUS_SET | _NEXT_SET:
                say_raw = re.sub(rf"\s*\b{re.escape(tok)}\b\.?\s*$", "", say_raw).strip()
            p_say, p_boxes, p_status = parse_id_selection_response(
                f"TARGET: {t_raw}\nSAY: {say_raw}", id_map
            )
            if p_say or say_raw:
                parsed_steps.append(
                    TutorStep(
                        say=(p_say or say_raw).strip(),
                        selected_boxes=p_boxes,
                        snap_status=p_status,
                        next_mode=NextTurnMode.CONTINUE,
                    )
                )
            continue
        if up.startswith("INTENT:"):
            intent_s = _match_enum(s.split(":", 1)[1], _INTENT_SET, intent_s)
        elif up.startswith("ACTION:"):
            action_s = _match_enum(s.split(":", 1)[1], _ACTION_SET, action_s)
        elif up.startswith("ASSESSMENT:"):
            status_s = _match_enum(s.split(":", 1)[1], _STATUS_SET, status_s)
        elif up.startswith("RATIONALE:"):
            rationale = s.split(":", 1)[1].strip()[:140]
        elif up.startswith("TARGET:"):
            target_line = s.split(":", 1)[1].strip()
        elif up.startswith("SAY:"):
            say_lines.append(s.split(":", 1)[1].strip())
        elif not any(
            up.startswith(p)
            for p in (
                "INTENT:",
                "ACTION:",
                "ASSESSMENT:",
                "RATIONALE:",
                "NEXT:",
                "REPLY_LANG:",
                "TARGET:",
                "STEP ",
            )
        ):
            say_lines.append(s)

    if parsed_steps:
        # All steps in the reply play continuously; reply-level NEXT applies after the last step!
        for i in range(len(parsed_steps) - 1):
            parsed_steps[i].next_mode = NextTurnMode.CONTINUE
        parsed_steps[-1].next_mode = (
            NextTurnMode.WAIT_ACTION
            if reply_next == NextTurnMode.WAIT_ACTION.value
            else NextTurnMode.WAIT_ANSWER
        )
        first = parsed_steps[0]
        return PedagogicalDecision(
            action=PedagogicalAction(action_s),
            intent=LearnerIntent(intent_s),
            assessment_status=UnderstandingStatus(status_s),
            rationale=rationale,
            next_mode=parsed_steps[-1].next_mode,
            spoken_reply=first.say,
            selected_boxes=first.selected_boxes,
            snap_status=first.snap_status,
            raw_target_line=target_line,
            steps=parsed_steps,
            reply_lang=reply_lang,
            reply_style=reply_style,
            language_lock=language_lock,
        )

    clean_say = " ".join(say_lines).strip()
    # Strip any trailing raw enum token (e.g. WAIT_FOR_RESPONSE) so TTS never speaks it
    for tok in _ACTION_SET | _INTENT_SET | _STATUS_SET | _NEXT_SET:
        clean_say = re.sub(rf"\s*\b{re.escape(tok)}\b\.?\s*$", "", clean_say).strip()
    target_and_say = f"TARGET: {target_line}\nSAY: {clean_say}"
    parsed_say, selected_boxes, snap_status = parse_id_selection_response(target_and_say, id_map)
    final_say = (parsed_say or clean_say).strip()
    fallback_step = TutorStep(
        say=final_say,
        selected_boxes=selected_boxes,
        snap_status=snap_status,
        next_mode=NextTurnMode.WAIT_ANSWER,
    )

    return PedagogicalDecision(
        action=PedagogicalAction(action_s),
        intent=LearnerIntent(intent_s),
        assessment_status=UnderstandingStatus(status_s),
        rationale=rationale,
        spoken_reply=final_say,
        selected_boxes=selected_boxes,
        snap_status=snap_status,
        raw_target_line=target_line,
        steps=[fallback_step] if final_say else [],
        reply_lang=reply_lang,
        reply_style=reply_style,
        language_lock=language_lock,
    )
