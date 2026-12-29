"""Real-time screenshot OCR and ribbon-control active tab detector (no hardcoding)."""

from __future__ import annotations

import hashlib
import io
import threading
import time
import uuid
from typing import Any

import numpy as np
from PIL import Image

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m07_5_demo.schemas import ObservedState

_TAB_SIGNATURES: dict[str, tuple[str, ...]] = {
    "Home": (
        "clipboard",
        "paste",
        "new slide",
        "layout",
        "reset",
        "section",
        "font",
        "paragraph",
        "drawing",
        "editing",
        "find",
        "replace",
        "select",
        "bullets",
        "align text",
        "convert to smartart",
        "dictate",
        "designer",
        "format painter",
        "cut",
        "copy",
        "bold",
        "italic",
    ),
    "Insert": (
        "tables",
        "table",
        "pictures",
        "screenshot",
        "photo album",
        "shapes",
        "icons",
        "smartart",
        "chart",
        "header",
        "footer",
        "wordart",
        "date & time",
        "slide number",
        "equation",
        "symbol",
        "text box",
        "comment",
        "link",
        "action",
        "video",
        "audio",
    ),
    "Design": (
        "themes",
        "variants",
        "customize",
        "slide size",
        "format background",
        "designer",
    ),
    "Transitions": (
        "transition to this slide",
        "transition",
        "morph",
        "push",
        "wipe",
        "split",
        "reveal",
        "random bars",
        "uncover",
        "cover",
        "sound",
        "apply to all",
        "advance slide",
        "on mouse click",
        "after:",
        "effect options",
        "cut",
    ),
    "Animations": (
        "advanced animation",
        "add animation",
        "animation pane",
        "animation painter",
        "trigger",
        "reorder animation",
        "move earlier",
        "move later",
        "entrance",
        "emphasis",
        "float in",
        "fly in",
        "appear",
        "grow & turn",
        "zoom",
        "swivel",
        "bounce",
        "delay",
        "start:",
        "on click",
        "with previous",
        "after previous",
        "duration",
        "effect options",
        "none",
        "fade",
    ),
    "Slide Show": (
        "from beginning",
        "from current slide",
        "present online",
        "custom slide show",
        "set up slide show",
        "hide slide",
        "rehearse timings",
        "record slide show",
        "monitors",
        "presenter view",
        "use subtitles",
        "record",
    ),
}

_TAB_HEADER_WORDS = {"home", "insert", "draw", "design", "transitions", "animations", "slide show"}

_OCR_ENGINE: Any | None = None
_OCR_LOCK = threading.Lock()
# Per-session Tier-0 cache: {session_id: (32x18_gray_thumb, monotonic_ts, observed_state)}
_FRAME_CACHE: dict[str, tuple[np.ndarray, float, ObservedState]] = {}
_CACHE_LOCK = threading.Lock()


def _compute_thumbnail(img: Image.Image) -> np.ndarray:
    """
    Input:
        img (Image.Image):
            Decoded RGB image from any desktop screen, mobile screen, or camera frame.

    Processing:
        1. Convert image to grayscale and resize to a tiny 32x18 matrix for fast diffing.

    Output:
        np.ndarray:
            Float32 grayscale thumbnail array used for perceptual MAD change detection.

    Edge Cases Considered:
        - Modality- and platform-independent; works identically on screens and cameras.
    """
    tiny = img.convert("L").resize((32, 18), Image.Resampling.BILINEAR)
    return np.asarray(tiny, dtype=np.float32)


def _get_ocr_engine() -> Any:
    """
    Input:
        None.

    Processing:
        1. Lazily instantiate `RapidOCR` once per process with CPU-tuned settings
           (`det_limit_side_len=480`) so model weights load only on first observation.

    Output:
        Any:
            Cached `RapidOCR` inference engine.

    Edge Cases Considered:
        - Lazy loading keeps FastAPI startup fast and avoids unused memory overhead.
        - Smaller `det_limit_side_len` cuts CPU detection latency across all platforms.
    """
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        import os

        from rapidocr_onnxruntime import RapidOCR

        low_mem = os.getenv("LOW_MEMORY_MODE", "").lower() == "true"
        side_len = 640 if low_mem else 800
        # The input crop is already capped at 800 px wide. The library's default
        # "min" mode enlarges a short ribbon crop before detection; "max" keeps
        # inference bounded by the pixels the learner actually sent.
        _OCR_ENGINE = RapidOCR(
            det_limit_side_len=side_len,
            det_limit_type="max",
            use_cls=False,
            intra_op_num_threads=1,
            inter_op_num_threads=1,
        )
    return _OCR_ENGINE


def validate_and_prepare_image(image_bytes: bytes, max_width: int = 1600) -> Image.Image:
    """
    Input:
        image_bytes (bytes):
            Raw uploaded PNG/JPEG/WebP screenshot bytes captured from browser canvas.
        max_width (int):
            Maximum width preserved for crisp ribbon text OCR.

    Processing:
        1. Validate payload is non-empty and decodes via Pillow into RGB.
        2. Downscale proportionally only if wider than `max_width`.

    Output:
        Image.Image:
            Normalized RGB Pillow image ready for OCR.

    Edge Cases Considered:
        - Rejects empty or corrupt image uploads with `ValidationError`.
    """
    if not image_bytes:
        raise ValidationError(message="Screenshot payload is empty.")
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception as exc:
        raise ValidationError(message=f"Invalid screenshot image format: {exc}") from exc

    if img.width < 100 or img.height < 100:
        raise ValidationError(message="Screenshot dimensions are too small for UI inspection.")
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
    return img


def identify_active_tab_from_boxes(
    items: list[tuple[str, float, float]],
) -> tuple[str, dict[str, int], list[str], float]:
    """
    Input:
        items (list[tuple[str, float, float]]):
            OCR detections as `(text, y_center_px, confidence)` triples.

    Processing:
        1. Locate the median `y_center` of PowerPoint ribbon tab header words
           (`Home`, `Insert`, `Transitions`, `Animations`, `Slide Show`).
        2. Restrict toolbar control scoring strictly to text BELOW the tab strip
           (`y > tab_y + 10`) so visible inactive tab labels never bias detection.
        3. Score each candidate tab by counting distinct matching toolbar control phrases.
        4. Require at least 1 strong signature hit and a strict lead over the runner-up;
           otherwise return `UNCERTAIN`.

    Output:
        tuple[str, dict[str, int], list[str], float]:
            `(active_tab, tab_scores, matched_evidence, confidence)`.

    Edge Cases Considered:
        - Returns `UNCERTAIN` on ties, non-PowerPoint frames, or unreadable ribbons.
        - Correctly distinguishes `Animations` vs `Transitions` even when both words
          appear side by side in the tab header bar.
    """
    # Detect tab header row even when OCR merges adjacent tab labels (e.g. FileHomeInsert...)
    header_ys = [
        y
        for txt, y, _conf in items
        if txt.strip().lower() in _TAB_HEADER_WORDS
        or sum(1 for w in _TAB_HEADER_WORDS if w in txt.strip().lower()) >= 3
    ]
    if not header_ys:
        return "UNCERTAIN", {tab: 0 for tab in _TAB_SIGNATURES}, [], 0.1

    median_y = float(np.median(header_ys))
    ribbon_start_y = median_y + 8.0
    ribbon_end_y = median_y + 145.0

    toolbar_texts = [
        (txt.strip(), conf)
        for txt, y, conf in items
        if ribbon_start_y < y <= ribbon_end_y and txt.strip()
    ]
    joined_lower = " | ".join(t.lower() for t, _ in toolbar_texts)

    scores: dict[str, int] = {tab: 0 for tab in _TAB_SIGNATURES}
    evidence_map: dict[str, list[str]] = {tab: [] for tab in _TAB_SIGNATURES}

    for tab, keywords in _TAB_SIGNATURES.items():
        for kw in keywords:
            if kw in joined_lower:
                scores[tab] += 1
                evidence_map[tab].append(kw)

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_tab, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0

    if top_score == 0 or top_score == second_score:
        return "UNCERTAIN", scores, [], 0.2

    margin = top_score - second_score
    conf = min(0.96, 0.55 + 0.1 * top_score + 0.05 * margin)
    return top_tab, scores, evidence_map[top_tab], round(conf, 2)


def extract_screen_observations(
    image_bytes: bytes,
    session_id: str,
    *,
    allow_cache: bool = False,
    max_cache_age_s: float = 4.0,
    diff_threshold: float = 3.5,
    non_blocking: bool = False,
    generic_perception: bool = False,
) -> ObservedState | None:
    """
    Input:
        image_bytes (bytes):
            Actual raw screenshot/camera frame bytes captured from the learner's device.
        session_id (str):
            Active tutoring session identifier.
        allow_cache (bool):
            When True, reuse the session's cached `ObservedState` if the frame has not
            materially changed within `max_cache_age_s`.
        max_cache_age_s (float):
            Maximum age in seconds for a cached observation to be reused.
        diff_threshold (float):
            Maximum grayscale thumbnail MAD below which a frame counts as unchanged.
        non_blocking (bool):
            When True, drop the call and return None immediately if OCR is busy so
            background ticks never queue behind user speech requests.

    Processing:
        1. Decode and resize frame while preserving readable UI text.
        2. Run Tier-0 32x18 grayscale MAD check BEFORE OCR when `allow_cache=True`.
        3. Acquire `_OCR_LOCK` (non-blocking if requested) and run CPU-tuned `RapidOCR`
           with `use_cls=False` (angle classifier disabled for live UI/camera frames).
        4. In generic mode, return only current-frame OCR elements and normalized boxes.
           App and tab heuristics are deliberately skipped.

    Output:
        ObservedState | None:
            Structured dynamic observation (or None when dropped under `non_blocking=True`).

    Edge Cases Considered:
        - Cross-platform and modality-agnostic cache gate (desktop, mobile, camera).
        - Never queues background ticks behind higher-priority live user questions.
    """
    t0 = time.perf_counter()
    img = validate_and_prepare_image(image_bytes, max_width=800)
    thumb = _compute_thumbnail(img)
    now_mono = time.monotonic()

    if allow_cache:
        with _CACHE_LOCK:
            cached = _FRAME_CACHE.get(session_id)
        if cached is not None:
            cached_thumb, cached_ts, cached_obs = cached
            if (now_mono - cached_ts) <= max_cache_age_s:
                mad = float(np.mean(np.abs(thumb - cached_thumb)))
                if mad <= diff_threshold:
                    cache_ms = round((time.perf_counter() - t0) * 1000, 1)
                    return cached_obs.model_copy(
                        update={
                            "ocr_latency_ms": cache_ms,
                            "observation_method": "CACHE_HIT_FRAME_UNCHANGED",
                        }
                    )

    # Focus on upper 42% (title bar + tab bar + ribbon/menus) for fast CPU OCR
    ribbon_limit_y = max(120, int(img.height * 0.40))
    crop_h = max(160, int(img.height * 0.48))
    arr = np.asarray(img.crop((0, 0, img.width, crop_h)))

    acquired = _OCR_LOCK.acquire(blocking=not non_blocking)
    if not acquired:
        return None
    try:
        # Keep lazy model construction inside the same lock as inference. This
        # prevents concurrent requests from allocating duplicate ONNX sessions.
        engine = _get_ocr_engine()
        raw_results, _elapse = engine(arr, use_cls=False)
    finally:
        _OCR_LOCK.release()
    ocr_ms = round((time.perf_counter() - t0) * 1000, 1)

    ribbon_items: list[tuple[str, float, float]] = []
    visible_text: list[str] = []
    ocr_boxes: list[dict[str, object]] = []
    fw = float(max(1, img.width))
    fh = float(max(1, img.height))
    if raw_results:
        for entry in raw_results:
            box, text_val, score_val = entry[0], str(entry[1]).strip(), float(entry[2])
            if not text_val:
                continue
            xs = [float(pt[0]) for pt in box]
            ys = [float(pt[1]) for pt in box]
            y_center = sum(ys) / float(len(ys))
            visible_text.append(text_val)
            ocr_boxes.append(
                {
                    "text": text_val,
                    "nx1": round(max(0.0, min(1.0, min(xs) / fw)), 4),
                    "ny1": round(max(0.0, min(1.0, min(ys) / fh)), 4),
                    "nx2": round(max(0.0, min(1.0, max(xs) / fw)), 4),
                    "ny2": round(max(0.0, min(1.0, max(ys) / fh)), 4),
                }
            )
            if y_center <= ribbon_limit_y:
                ribbon_items.append((text_val, y_center, score_val))

    if generic_perception:
        generic_elements: list[str] = []
        for text_val in visible_text:
            if text_val not in generic_elements and len(text_val) <= 80:
                generic_elements.append(text_val)
            if len(generic_elements) >= 60:
                break
        limitations = []
        if not visible_text:
            limitations.append("No readable text detected in the captured screen frame.")
        obs = ObservedState(
            observation_id=f"obs_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            application_name="UNKNOWN",
            active_ui_tab="UNCERTAIN",
            visible_text=visible_text[:80],
            visible_ui_elements=generic_elements,
            current_application_state=(
                f"Current screen; {len(generic_elements)} readable elements detected"
            ),
            supporting_evidence=[
                f"frame:{hashlib.sha256(image_bytes).hexdigest()[:12]}",
                f"dim:{img.width}x{img.height}",
            ],
            observation_method="LOCAL_OCR_RAPIDOCR_GENERIC",
            provider_name="RapidOCR (ONNX CPU)",
            model_identifier="rapidocr-onnxruntime",
            confidence=min(0.95, 0.35 + 0.02 * len(generic_elements)),
            ocr_latency_ms=ocr_ms,
            ocr_boxes=ocr_boxes[:80],
            limitations=limitations,
        )
        with _CACHE_LOCK:
            _FRAME_CACHE[session_id] = (thumb, time.monotonic(), obs)
        return obs

    def _detect_underline_tab() -> str | None:
        """
        Input:
            None (reads `raw_results` and `arr` from enclosing scope).

        Processing:
            1. Locate header tab bounding boxes on the ribbon row.
            2. Scan RGB pixels right underneath for PowerPoint's warm orange-red
               active-tab underline bar (`r > 155, g < 120, b < 90, r - g > 55`).
            3. Return the tab label sitting closest above that underline bar.

        Output:
            str | None:
                Detected active tab name (`Home`, `Transitions`, `Animations`, etc.) or None.

        Edge Cases Considered:
            - Returns None cleanly when no orange-red accent underline exists.
        """
        if not raw_results:
            return None
        header_boxes = [
            (str(e[1]).strip(), e[0])
            for e in raw_results
            if str(e[1]).strip().lower() in _TAB_HEADER_WORDS
        ]
        if not header_boxes:
            return None
        y_top = int(max(min(pt[1] for pt in b) for _, b in header_boxes))
        y_bot = int(
            min(arr.shape[0] - 1, max(max(pt[1] for pt in b) for _, b in header_boxes) + 18)
        )
        band = arr[max(0, y_top) : max(y_top + 1, y_bot), :, :]
        if band.size == 0:
            return None
        r = band[:, :, 0].astype(np.int16)
        g = band[:, :, 1].astype(np.int16)
        b = band[:, :, 2].astype(np.int16)
        mask = (r > 155) & (g < 120) & (b < 90) & ((r - g) > 55)
        col_hits = mask.sum(axis=0)
        if int(col_hits.max()) < 2:
            return None
        accent_x = float(np.argmax(col_hits))
        best_tab, best_dist = None, 1e9
        for name, box in header_boxes:
            cx = sum(pt[0] for pt in box) / float(len(box))
            dist = abs(cx - accent_x)
            if dist < best_dist and dist < 65.0:
                best_dist = dist
                best_tab = name.title()
        return best_tab

    frame_hash = hashlib.sha256(image_bytes).hexdigest()[:12]
    joined_all = " ".join(t.lower() for t in visible_text)
    ribbon_lower = " ".join(t.lower() for t, _y, _c in ribbon_items)
    header_hits_on_ribbon = sum(1 for w in _TAB_HEADER_WORDS if w in ribbon_lower)
    # Strict PowerPoint detection: must look like an actual PowerPoint window, NOT code/docs
    is_ide_or_code = any(
        tok in joined_all
        for tok in (
            "def ",
            "import ",
            "powershell",
            "terminal",
            "explorer",
            "antigravity ide",
            "visual studio code",
            "vs code",
        )
    )
    is_ppt = (not is_ide_or_code) and (
        header_hits_on_ribbon >= 4
        or ("powerpoint" in ribbon_lower and header_hits_on_ribbon >= 3)
    )
    if is_ppt:
        app_name = "Microsoft PowerPoint"
        underline_tab = _detect_underline_tab()
        active_tab, tab_scores, matched_evidence, confidence = identify_active_tab_from_boxes(
            ribbon_items
        )
        # Pixel underline bar is authoritative when OCR toolbar keywords are sparse or tied
        if active_tab == "UNCERTAIN" and underline_tab is not None:
            active_tab = underline_tab
            matched_evidence = [f"accent_underline:{underline_tab}"]
            confidence = 0.88
    else:
        if is_ide_or_code:
            app_name = "IDE / Code Editor"
        elif "whatsapp" in joined_all or "chats" in joined_all and "message yourself" in joined_all:
            app_name = "WhatsApp"
        elif "notepad" in joined_all:
            app_name = "Notepad"
        elif "excel" in joined_all:
            app_name = "Microsoft Excel"
        elif "chrome" in joined_all or "google" in joined_all:
            app_name = "Browser"
        else:
            app_name = "UNRELATED_APPLICATION"
        active_tab = "APPLICATION_MISMATCH"
        tab_scores = {tab: 0 for tab in _TAB_SIGNATURES}
        matched_evidence = []
        confidence = 0.0

    ui_elements: list[str] = []
    for txt in visible_text:
        if txt not in ui_elements and len(txt) <= 40:
            ui_elements.append(txt)
        if len(ui_elements) >= 35:
            break

    limitations: list[str] = []
    if not visible_text:
        limitations.append("No readable text detected in the upper screen ribbon region.")
    if active_tab == "UNCERTAIN":
        limitations.append(
            "Active ribbon tab could not be reliably distinguished from visible controls."
        )
    if not is_ppt:
        limitations.append("Microsoft PowerPoint window not clearly confirmed in upper ribbon.")

    if active_tab == "APPLICATION_MISMATCH":
        state_summary = f"{app_name} — unrelated screen (not PowerPoint)"
    elif active_tab != "UNCERTAIN":
        state_summary = f"{app_name} — {active_tab} tab active"
    else:
        state_summary = f"{app_name} — active tab uncertain"
    obs = ObservedState(
        observation_id=f"obs_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        application_name=app_name,
        active_ui_tab=active_tab,
        visible_text=visible_text[:60],
        visible_ui_elements=ui_elements,
        observed_action_candidates=(
            [f"Currently viewing {active_tab} tab"]
            if active_tab not in ("UNCERTAIN", "APPLICATION_MISMATCH")
            else []
        ),
        current_application_state=state_summary,
        supporting_evidence=[f"frame:{frame_hash}", f"dim:{img.width}x{img.height}"]
        + [f"toolbar:{e}" for e in matched_evidence[:8]],
        observation_method="LOCAL_OCR_RAPIDOCR",
        provider_name="RapidOCR (ONNX CPU)",
        model_identifier="rapidocr-onnxruntime",
        confidence=confidence,
        ocr_latency_ms=ocr_ms,
        tab_scores=tab_scores,
        ocr_boxes=ocr_boxes[:60],
        limitations=limitations,
    )
    with _CACHE_LOCK:
        _FRAME_CACHE[session_id] = (thumb, time.monotonic(), obs)
    return obs
