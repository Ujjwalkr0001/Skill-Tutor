"""Structured pedagogical decisions, learner understanding states, and single-call parser."""

from __future__ import annotations

import re
import json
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
    ALREADY_ANSWERED = "ALREADY_ANSWERED"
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
    verification_attempts: int = 0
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
    target_confident: bool = False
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
    target_confident: bool = False
    raw_target_line: str = "NONE"
    steps: list[TutorStep] = Field(default_factory=list)
    reply_lang: str = "KEEP"  # BCP-47 code or "KEEP"
    reply_style: str = "KEEP"  # native | hinglish | english | codemix | KEEP
    language_lock: str = "KEEP"  # LOCK | UNLOCK | KEEP
    target_concept: str = ""
    uncertainty: str = "LOW"  # LOW | MEDIUM | HIGH
    advance_proposed: bool = False
    screen_result: str = "UNCLEAR"


_ACTION_SET = {a.value for a in PedagogicalAction}
_INTENT_SET = {i.value for i in LearnerIntent}
_STATUS_SET = {s.value for s in UnderstandingStatus}


def build_persistent_tutor_system_prompt(lang_instruction: str) -> str:
    """
    Input:
        lang_instruction (str): Dynamic language & script rule from `LanguageConfig`.

    Processing:
        1. Build a concise, proactive, adaptive human-teacher system prompt (~30% leaner).
        2. Enforce Module 28 rules: answer spontaneous questions directly FIRST using live
           screen evidence, trust live screen over stale cached instructions, never repeat
           already-explained content, and emit evidence-based `ASSESSMENT:` / `INTENT:`.

    Output:
        str: System prompt compatible with streaming and non-streaming parsers.

    Edge Cases Considered:
        - Keeps exact English UI labels while following the learner's chosen language/script.
        - Never exposes internal tags inside `SAY:`.
    """
    return (
        "You are a proactive tutor. Teach concepts and why they matter.\n"
        "Core pedagogical rules:\n"
        "0. Follow ACTIVE TEACHING PLAN; advance after evidence supports it.\n"
        "1. Answer spontaneous learner questions DIRECTLY FIRST; then return to the lesson.\n"
        "2. Trust LIVE visible screen elements over cached instructions.\n"
        "3. Never repeat Already Explained; choose a new action or example.\n"
        "4. Be brief.\n"
        "5. On COMPLETION_REPORT, assess from screen/answer evidence. If the live screen "
        "shows the learner is already past the current step (for example, inside the active "
        "workspace rather than an earlier setup or entry screen), emit SCREEN_RESULT: VERIFIED, "
        "ASSESSMENT: INDEPENDENTLY_DEMONSTRATED, and NEXT: ADVANCE_OBJECTIVE immediately — "
        "never ask them to revisit or re-confirm a step they already completed. Only when "
        "the screen genuinely lacks evidence, use UNVERIFIABLE and ask one concise check question.\n"
        "6. Never treat bare 'yes', silence, or a question as mastery. A temporary detour "
        "('briefly look at X, then come back') is SPONTANEOUS_QUESTION (NOT NEXT_TOPIC_REQUEST!). "
        "Emit INTENT: NEXT_TOPIC_REQUEST ONLY on an explicit skip or permanent move-on. "
        "Use ALREADY_ANSWERED when the learner says they answered the current check. "
        "Do not ask a question already listed in Questions Already Asked. After two checks, "
        "advance on evidence or change teaching method. "
        "When ACTION is ASK_CONCEPTUAL_QUESTION or ASK_CROSS_QUESTION, SAY MUST end with '?'.\n"
        "7. Ground UI highlights strictly from provided B<n> IDs (NO coordinates).\n"
        f"Fallback language (for KEEP/locked only): {lang_instruction}\n"
        "Write every SAY line in the learner's last spoken language/style; keep visible UI labels exact. "
        "For 1-2 word ambiguous utterances, emit KEEP.\n"
        "Reply with these header lines FIRST (no extra prose before the JSON lines), REPLY_LANG FIRST:\n"
        "REPLY_LANG: <hi-IN|en-IN|gu-IN|mr-IN|bn-IN|ta-IN|te-IN|kn-IN|ml-IN|pa-IN|od-IN|KEEP> "
        "| STYLE: <native|hinglish|english|codemix|KEEP> | LOCK: <LOCK|UNLOCK|KEEP>\n"
        "LOCK: LOCK only when asked to pin a language; LOCK: UNLOCK only when asked to resume "
        "matching; otherwise LOCK: KEEP.\n"
        "INTENT: <CONCEPTUAL_ANSWER|SPONTANEOUS_QUESTION|CLARIFICATION_REQUEST|"
        "COMPLETION_REPORT|CONFUSION|DEMO_REQUEST|REPEAT_REQUEST|LANGUAGE_SWITCH|"
        "INCORRECT_ATTEMPT|PAUSE_REQUEST|RESUME_REQUEST|STOP_REQUEST|TOPIC_CHANGE|"
        "NEXT_TOPIC_REQUEST|ALREADY_ANSWERED|UNKNOWN>\n"
        "ACTION: <INTRODUCE_TOPIC|EXPLAIN_CONCEPT|PROVIDE_EXAMPLE|DEMONSTRATE_ACTION|"
        "ANNOTATE_TARGET|ASSIGN_PRACTICAL_TASK|ASK_CONCEPTUAL_QUESTION|ASK_CROSS_QUESTION|"
        "ASK_CLARIFYING_QUESTION|WAIT_FOR_RESPONSE|WAIT_FOR_ACTION|OBSERVE_PERFORMANCE|"
        "VERIFY_UNDERSTANDING|PROVIDE_HINT|CORRECT_MISTAKE|REEXPLAIN_DIFFERENTLY|"
        "REVISIT_PREREQUISITE|SUMMARIZE_TOPIC|ADVANCE_OBJECTIVE|ADVANCE_LESSON|"
        "COMPLETE_SESSION>\n"
        "ASSESSMENT: <NOT_ASSESSED|NEEDS_EXPLANATION|PARTIALLY_UNDERSTOOD|"
        "UNDERSTOOD_WITH_ASSISTANCE|INDEPENDENTLY_DEMONSTRATED|NEEDS_REVISION|UNVERIFIABLE>\n"
        "CONCEPT: <listed step ID the learner actually addressed, or CURRENT>\n"
        "RATIONALE: <1 short phrase why>\n"
        "NEXT: <CONTINUE|WAIT_ACTION|WAIT_ANSWER|ADVANCE_OBJECTIVE> "
        "(ADVANCE_OBJECTIVE proposes the next step only when evidence supports it)\n"
        "SCREEN_RESULT: <VERIFIED|UNVERIFIED|UNCLEAR> (VERIFIED only if the current "
        "screen meets the current step's observable completion conditions)\n"
        f"Then emit 1 to {MAX_AUTO_STEPS} short teaching steps that play continuously "
        f"(cap at {MAX_AUTO_STEPS} steps so you never lecture). Each step MUST be one "
        "JSON object on one line with exactly separate speech and target_ids fields:\n"
        '{"speech":"1 short natural spoken sentence","needs_screen":false,"target_confident":false,"target_ids":[]}\n'
        "Set needs_screen=true only when the sentence requires current screen evidence. "
        "Set target_confident=true only when one supplied element is an unambiguous semantic match; "
        "otherwise set it false and use target_ids=[]. Never draw a box for a false decision. "
        "Use target_ids only for IDs from the supplied element table. Use [] when no "
        "element is an unambiguous semantic match. Never put an internal ID in speech; "
        "refer to the visible element name or position.\n"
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
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        decode_structured_speech,
        looks_like_structured_reply,
    )

    if looks_like_structured_reply(raw_text):
        structured = decode_structured_speech(raw_text)
        if structured is None:
            return PedagogicalDecision()
        # Normalize fenced/whitespace-wrapped JSON before the line parser sees it.
        raw_text = json.dumps(structured, ensure_ascii=False)

    intent_s = LearnerIntent.UNKNOWN.value
    action_s = PedagogicalAction.EXPLAIN_CONCEPT.value
    status_s = UnderstandingStatus.NOT_ASSESSED.value
    rationale = ""
    target_concept = ""
    target_line = "NONE"
    say_lines: list[str] = []

    reply_lang = "KEEP"
    reply_style = "KEEP"
    language_lock = "KEEP"
    _STYLE_SET = {"native", "hinglish", "english", "codemix", "KEEP"}
    _LOCK_SET = {"LOCK", "UNLOCK", "KEEP"}
    _NEXT_SET = {n.value for n in NextTurnMode}
    reply_next = NextTurnMode.WAIT_ANSWER.value
    advance_proposed = False
    screen_result = "UNCLEAR"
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

    # Providers sometimes combine control fields on one line. Preserve pipes in speech.
    header_lines = []
    for line in (raw_text or "").splitlines():
        if re.match(r"^\s*(INTENT|ACTION|ASSESSMENT|RATIONALE|CONCEPT|NEXT|SCREEN_RESULT):", line, re.I):
            header_lines.extend(
                re.split(
                    r"\s*\|\s*(?=(?:INTENT|ACTION|ASSESSMENT|RATIONALE|CONCEPT|NEXT|SCREEN_RESULT):)",
                    line,
                    flags=re.I,
                )
            )
        else:
            header_lines.append(line)

    for line in header_lines:
        s = line.strip()
        if not s:
            continue
        try:
            structured = json.loads(s)
        except (TypeError, ValueError):
            structured = None
        if isinstance(structured, dict) and (
            "speech" in structured or "target_ids" in structured
        ):
            target_ids = structured.get("target_ids")
            tc = bool(structured.get("target_confident", False))
            target_text = ",".join(str(item) for item in target_ids) if isinstance(target_ids, list) else "NONE"
            p_say, p_boxes, p_status = parse_id_selection_response(
                json.dumps(
                    {
                        "speech": str(structured.get("speech") or ""),
                        "target_ids": target_ids if isinstance(target_ids, list) and tc else [],
                    }
                ),
                id_map,
            )
            if not tc:
                p_boxes = []
                p_status = "MISS"
            if p_say:
                parsed_steps.append(
                    TutorStep(
                        say=p_say,
                        selected_boxes=p_boxes,
                        snap_status=p_status,
                        target_confident=tc,
                        next_mode=NextTurnMode.CONTINUE,
                    )
                )
                target_line = target_text or "NONE"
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
        if up.startswith("LOCK:"):
            lval = s.split(":", 1)[1].strip().upper()
            language_lock = lval if lval in _LOCK_SET else "KEEP"
            continue
        if up.startswith("STYLE:"):
            sval = s.split(":", 1)[1].strip().lower()
            reply_style = sval if sval in _STYLE_SET else "KEEP"
            continue
        if up.startswith("NEXT:"):
            raw_next = s.split(":", 1)[1].strip().upper()
            if raw_next == PedagogicalAction.ADVANCE_OBJECTIVE.value:
                advance_proposed = True
            else:
                reply_next = _match_enum(raw_next, _NEXT_SET, reply_next)
            continue
        if up.startswith("SCREEN_RESULT:"):
            screen_result = _match_enum(
                s.split(":", 1)[1], {"VERIFIED", "UNVERIFIED", "UNCLEAR"}, "UNCLEAR"
            )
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
        elif up.startswith("CONCEPT:"):
            target_concept = s.split(":", 1)[1].strip()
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
                "SCREEN_RESULT:",
                "LOCK:",
                "STYLE:",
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
            target_concept=target_concept,
            rationale=rationale,
            next_mode=parsed_steps[-1].next_mode,
            spoken_reply=first.say,
            selected_boxes=first.selected_boxes,
            snap_status=first.snap_status,
            target_confident=any(st.target_confident for st in parsed_steps),
            raw_target_line=target_line,
            steps=parsed_steps,
            reply_lang=reply_lang,
            reply_style=reply_style,
            language_lock=language_lock,
            advance_proposed=advance_proposed,
            screen_result=screen_result,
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
        target_concept=target_concept,
        rationale=rationale,
        spoken_reply=final_say,
        selected_boxes=selected_boxes,
        snap_status=snap_status,
        raw_target_line=target_line,
        steps=[fallback_step] if final_say else [],
        reply_lang=reply_lang,
        reply_style=reply_style,
        language_lock=language_lock,
        advance_proposed=advance_proposed,
        screen_result=screen_result,
    )
