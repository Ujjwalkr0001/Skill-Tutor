"""Generate function-level Graphviz diagram for Module 7.11 On-Demand Gemma 4."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-7.11.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-7.11.png"

DOT_SOURCE = """digraph Module_7_11_OnDemand_Gemma {
    rankdir=TB;
    node [shape=box, style="rounded,filled", fillcolor="#1e293b", fontcolor="#f8fafc",
          color="#38bdf8", fontname="Segoe UI"];
    edge [color="#94a3b8", fontcolor="#cbd5e1", fontname="Segoe UI", fontsize=9];

    bg [label="update_local_frame() -> LatestFrameStore\\n(Local only — NO Gemma call!)"];
    uia [label="update_local_screen_state() -> ScreenState\\n(UIA / Cached OCR — NO Gemma call!)"];
    eou [label="handle_end_of_utterance()\\n(Finalized transcript + permission check)"];
    router [label="ScreenUnderstandingRouter.select_route()\\n(is_visual_question + ProceduralStateMatcher)"];
    bypass [label="BYPASS_NON_VISUAL\\n(0 Gemma, 0 OCR)"];
    local [label="LOCAL_DETERMINISTIC\\n(0 Gemma, 0 LLM)"];
    cache [label="VisualObservationCache.lookup()\\n(Cache HIT -> 0 Gemma)"];
    budget [label="GemmaBudgetGuard.reserve()\\n(Dedup utterance_id + Session/Daily cap)"];
    gemma [label="SarvamGemmaVisionProvider.answer_visual_question()\\n(1 JPEG, model=gemma4, NO auto-retry)"];

    bg -> eou [style=dashed, label="Read latest ONLY at end-of-turn"];
    uia -> router;
    eou -> router;
    router -> bypass [label="Non-visual"];
    router -> local [label="Local sufficient"];
    router -> cache [label="Visual + fresh frame"];
    cache -> budget [label="Cache miss"];
    budget -> gemma [label="Approved (max 1/utterance)"];
}
"""


def generate_graph_7_11() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write DOT graph source to `docs/graphs/graph-7.11.dot`.
        2. Render high-contrast PNG explicitly marking background frames blocked from Gemma.

    Output:
        tuple[Path, Path]:
            Generated `(dot_path, png_path)` tuple.

    Edge Cases Considered:
        - Creates parent directories automatically if missing.
    """
    DOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")

    steps = [
        ("1. Local Background Capture", "update_local_frame() -> LatestFrameStore [BLOCKED from Gemma]"),
        ("2. Local ScreenState", "update_local_screen_state() (UIA / Cached OCR) [0 Gemma calls]"),
        ("3. Confirmed End-of-Turn", "handle_end_of_utterance() (finalized transcript + consent)"),
        ("4. Deterministic Router", "is_visual_question() -> BYPASS / LOCAL_DETERMINISTIC / VISION"),
        ("5. Visual Observation Cache", "VisualObservationCache.lookup() [HIT -> 0 API call]"),
        ("6. Atomic Budget & Dedup Guard", "GemmaBudgetGuard.reserve() (max 1/utterance, session/daily cap)"),
        ("7. Single-Shot Sarvam Gemma 4", "POST /v2/chat/completions model=gemma4 (1 JPEG, no auto-retry)"),
    ]
    w, h = 1100, 880
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    draw.text(
        (34, 24),
        "HunarVerse AI — Module 7.11 On-Demand Gemma 4 (Strict End-of-Utterance Policy)",
        fill=(56, 189, 248),
        font=font,
    )
    y = 70
    for idx, (title, sub) in enumerate(steps):
        outline = (251, 113, 133) if idx == 0 else (56, 189, 248)
        draw.rounded_rectangle(
            (60, y, w - 60, y + 78),
            radius=12,
            fill=(30, 41, 59),
            outline=outline,
            width=2,
        )
        draw.text((84, y + 16), title, fill=(248, 250, 252), font=font)
        draw.text((84, y + 44), sub, fill=(203, 213, 225), font=font)
        if idx < len(steps) - 1:
            mx = w // 2
            draw.line((mx, y + 78, mx, y + 104), fill=(148, 163, 184), width=3)
            draw.polygon([(mx - 7, y + 98), (mx + 7, y + 98), (mx, y + 108)], fill=(56, 189, 248))
        y += 108

    img.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    dp, pp = generate_graph_7_11()
    print(f"Generated: {dp.name}, {pp.name}")
