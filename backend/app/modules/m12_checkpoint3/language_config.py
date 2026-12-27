"""Dynamic multilingual LanguageConfig backed by Sarvam AI verified language codes."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

# Verified BCP-47 language registry for Sarvam AI (Saaras v4 STT, 105B LLM, Bulbul TTS)
SUPPORTED_LANGUAGES: dict[str, dict[str, str]] = {
    "hi-IN": {
        "name": "Hindi",
        "native_name": "हिन्दी",
        "script": "Devanagari",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "en-IN": {
        "name": "English",
        "native_name": "English",
        "script": "Latin",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "gu-IN": {
        "name": "Gujarati",
        "native_name": "ગુજરાતી",
        "script": "Gujarati",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "mr-IN": {
        "name": "Marathi",
        "native_name": "मराठी",
        "script": "Devanagari",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "bn-IN": {
        "name": "Bengali",
        "native_name": "বাংলা",
        "script": "Bengali",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "ta-IN": {
        "name": "Tamil",
        "native_name": "தமிழ்",
        "script": "Tamil",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "te-IN": {
        "name": "Telugu",
        "native_name": "తెలుగు",
        "script": "Telugu",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "kn-IN": {
        "name": "Kannada",
        "native_name": "ಕನ್ನಡ",
        "script": "Kannada",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "ml-IN": {
        "name": "Malayalam",
        "native_name": "മലയാളം",
        "script": "Malayalam",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "pa-IN": {
        "name": "Punjabi",
        "native_name": "ਪੰਜਾਬੀ",
        "script": "Gurmukhi",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
    "od-IN": {
        "name": "Odia",
        "native_name": "ଓଡ଼ିଆ",
        "script": "Odia",
        "tts_voice_v3": "priya",
        "tts_voice_v4": "shubh_enhi_ads",
    },
}

_ALIASES: dict[str, str] = {
    "hi": "hi-IN",
    "hindi": "hi-IN",
    "हिन्दी": "hi-IN",
    "हिंदी": "hi-IN",
    "en": "en-IN",
    "english": "en-IN",
    "अंग्रेजी": "en-IN",
    "gu": "gu-IN",
    "gujarati": "gu-IN",
    "ગુજરાતી": "gu-IN",
    "गुजराती": "gu-IN",
    "mr": "mr-IN",
    "marathi": "mr-IN",
    "मराठी": "mr-IN",
    "bn": "bn-IN",
    "bengali": "bn-IN",
    "bangla": "bn-IN",
    "বাংলা": "bn-IN",
    "ta": "ta-IN",
    "tamil": "ta-IN",
    "தமிழ்": "ta-IN",
    "te": "te-IN",
    "telugu": "te-IN",
    "తెలుగు": "te-IN",
    "kn": "kn-IN",
    "kannada": "kn-IN",
    "ಕನ್ನಡ": "kn-IN",
    "ml": "ml-IN",
    "malayalam": "ml-IN",
    "മലയാളം": "ml-IN",
    "pa": "pa-IN",
    "punjabi": "pa-IN",
    "ਪੰਜਾਬੀ": "pa-IN",
    "or": "od-IN",
    "or-in": "od-IN",
    "od": "od-IN",
    "od-in": "od-IN",
    "odia": "od-IN",
    "oriya": "od-IN",
    "ଓଡ଼ିଆ": "od-IN",
}


class LanguageConfig(BaseModel):
    """Structured language configuration separating teaching, input, resource, & target skill."""

    teaching_language: str = "en-IN"
    teaching_language_name: str = "English"
    learner_input_language: str = "unknown"
    resource_languages: list[str] = Field(default_factory=lambda: ["en"])
    target_learning_language: str | None = None
    preferred_script: str = "Latin"
    speech_recognition_language: str = "unknown"
    speech_synthesis_language: str = "en-IN"
    speech_synthesis_voice: str = "shubh_enhi_ads"
    current_style: str = "native"  # native | hinglish | english | codemix
    language_locked: bool = False
    code_switching_policy: str = "preserve_ui_labels_and_tech_terms"


def normalize_language_code(raw: str | None) -> str:
    """
    Input:
        raw (str | None): Short code (`hi`, `gu`), BCP-47 (`mr-IN`), or language name (`Marathi`).

    Processing:
        1. Normalize case/whitespace and resolve against `SUPPORTED_LANGUAGES` and `_ALIASES`.

    Output:
        str: Canonical BCP-47 code supported by Sarvam AI (defaults cleanly to `en-IN` if empty).

    Edge Cases Considered:
        - Preserves exact BCP-47 code when already supported.
        - Never silently substitutes Hindi for Gujarati or Marathi.
    """
    if not raw or not raw.strip():
        return "en-IN"
    val = raw.strip()
    if val in SUPPORTED_LANGUAGES:
        return val
    low = val.lower()
    if low in _ALIASES:
        return _ALIASES[low]
    prefix = low.split("-")[0]
    if prefix in _ALIASES:
        return _ALIASES[prefix]
    for code in SUPPORTED_LANGUAGES:
        if code.lower() == low:
            return code
    return "en-IN"


def resolve_language_config(
    teaching_language: str | None,
    learner_input_language: str | None = None,
    resource_languages: list[str] | None = None,
    target_learning_language: str | None = None,
    code_switching_policy: str = "preserve_ui_labels_and_tech_terms",
) -> LanguageConfig:
    """
    Input:
        teaching_language (str | None): Learner's chosen explanation language.
        learner_input_language (str | None): Optional STT language hint (`unknown` = auto-detect).
        resource_languages (list[str] | None): Languages of acquired educational materials.
        target_learning_language (str | None): Optional target language when studying a language.
        code_switching_policy (str): Policy controlling UI labels/technical terminology retention.

    Processing:
        1. Canonicalize `teaching_language` using `SUPPORTED_LANGUAGES`.
        2. Keep `resource_languages` and `target_learning_language` strictly separated from
           `teaching_language` so studying French with English resources in Gujarati works cleanly.

    Output:
        LanguageConfig: Validated configuration propagated across curriculum, session, and voice.

    Edge Cases Considered:
        - Never infers `teaching_language` from `target_learning_language` or `resource_languages`.
    """
    bcp47 = normalize_language_code(teaching_language)
    meta = SUPPORTED_LANGUAGES[bcp47]
    stt_lang = (
        normalize_language_code(learner_input_language)
        if learner_input_language and learner_input_language.strip().lower() != "unknown"
        else "unknown"
    )
    return LanguageConfig(
        teaching_language=bcp47,
        teaching_language_name=meta["name"],
        learner_input_language=stt_lang,
        resource_languages=list(resource_languages or ["en"]),
        target_learning_language=target_learning_language,
        preferred_script=meta["script"],
        speech_recognition_language=stt_lang,
        speech_synthesis_language=bcp47,
        speech_synthesis_voice=meta["tts_voice_v3"],
        code_switching_policy=code_switching_policy,
    )


def build_language_prompt_instruction(cfg: LanguageConfig) -> str:
    """
    Input:
        cfg (LanguageConfig): Active validated session language configuration.

    Processing:
        1. Generate a dynamic LLM directive honoring `teaching_language` and
           `current_style` (`native`, `hinglish`, `english`, `codemix`) while
           preserving exact application UI labels and technical identifiers.

    Output:
        str: Dynamic language instruction for Sarvam reasoning prompts.

    Edge Cases Considered:
        - Preserves Hinglish (code-mixed Hindi + English) without forcing pure Hindi or English.
    """
    if cfg.current_style == "hinglish":
        return (
            "Respond naturally in Hinglish (Hindi-English code-mixed Roman script, matching "
            "the learner's style — do NOT convert to pure formal Hindi or pure English). "
            "Keep actual application UI labels (like Insert, Home, Comments, Wrap Text) exact."
        )
    if cfg.teaching_language == "en-IN" or cfg.current_style == "english":
        return (
            "Respond in clear, simple, conversational English. Keep technical and UI terms exact."
        )
    return (
        f"Respond naturally in {cfg.teaching_language_name} ({cfg.preferred_script} script). "
        f"Do NOT drift into a different regional language or script. "
        "Keep actual English application UI labels (such as Insert, Home, Design, New Slide), "
        "shortcuts, and technical/code identifiers exact so instructions stay clear."
    )


def detect_language_switch_request(text: str) -> str | None:
    """
    Input:
        text (str): Learner's spoken or typed utterance.

    Processing:
        1. Check for explicit language-switch phrasing (e.g. 'explain in Marathi',
           'Gujarati mein batao', 'switch to English', 'मराठीत सांगा').

    Output:
        str | None: Target BCP-47 language code if a switch was requested, else None.

    Edge Cases Considered:
        - Avoids false triggers on normal questions mentioning a language skill itself
          unless paired with switch/explain/speak intent words.
    """
    low = text.strip().lower()
    if not low:
        return None
    intent_words = (
        "explain",
        "switch",
        "change language",
        "speak in",
        "reply in",
        "answer in",
        "talk in",
        "batao",
        "samjhao",
        "bolo",
        "mein",
        "me ",
        "instead",
        "सांगा",
        "બતાવો",
        "समझाओ",
        "बोलो",
    )
    if not any(w in low for w in intent_words):
        return None
    for alias, code in _ALIASES.items():
        if len(alias) <= 2:
            continue
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", low):
            return code
    return None
