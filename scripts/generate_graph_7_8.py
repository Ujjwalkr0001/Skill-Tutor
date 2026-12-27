"""Generate Module 7.8 real-time multimodal conversation architecture diagram."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-7.8.dot"
PNG_PATH = GRAPHS_DIR / "graph-7.8.png"

STEPS = [
    ("data", "Live Call UI (Web /demo & Electron Companion)\nMic (VAD + AEC) + Screen/Camera", "#E0E7FF", "#4F46E5", "streams"),
    ("box", "LiveSessionManager + SharedMultimodalContext\n(5 Independent State Dimensions)", "#DBEAFE", "#2563EB", "events"),
    ("diamond", "classify_turn() (Hindi/Hinglish/EN)\nvs Module 7.7 Visual Event Bridge", "#FEF3C7", "#D97706", "speech items"),
    ("box", "SpeechArbiter (Unified Priority Queue)\n+ interrupt_active_response() (Gen ID)", "#DCFCE7", "#16A34A", "ResponseEnvelope"),
    ("box", "StreamingTextSegmenter\n(Phrase/Danda Boundary Buffering)", "#DCFCE7", "#16A34A", "clauses"),
    ("external", "Sarvam AI (Saaras v4 / 105B / Bulbul v4-flash)\nVerified WS Endpoints + REST Fallback", "#F1F5F9", "#475569", "audio chunks"),
    ("data", "Immediate Playback & Client Barge-In Gate", "#E0E7FF", "#4F46E5", ""),
]


def generate_graph_7_8() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-7.8.dot`.
        2. Render `docs/graphs/graph-7.8.png` via Graphviz `dot` if installed, else Pillow.

    Output:
        tuple[Path, Path]:
            `(dot_path, png_path)`.

    Edge Cases Considered:
        - Deterministic offline rendering when Graphviz `dot` is unavailable.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "digraph HunarVerse_Module_7_8 {",
        "    rankdir=TB;",
        '    fontname="Segoe UI";',
        '    labelloc="t";',
        '    label="HunarVerse AI — Module 7.8 Live Multimodal Conversation Engine";',
    ]
    for i, (_shape, label, fill, outline, _edge) in enumerate(STEPS):
        safe = label.replace('"', '\\"').replace("\n", "\\n")
        lines.append(
            f'    n{i} [label="{safe}", shape=box, style="rounded,filled", '
            f'fillcolor="{fill}", color="{outline}"];'
        )
    for i in range(len(STEPS) - 1):
        lines.append(f'    n{i} -> n{i + 1} [label="{STEPS[i][4]}"];')
    lines.append("}")
    DOT_PATH.write_text("\n".join(lines), encoding="utf-8")

    dot_bin = shutil.which("dot")
    if dot_bin:
        subprocess.run([dot_bin, "-Tpng", str(DOT_PATH), "-o", str(PNG_PATH)], check=True)
    else:
        width, height = 1500, 170 + len(STEPS) * 124
        image = Image.new("RGB", (width, height), "#FFFFFF")
        draw = ImageDraw.Draw(image)
        title_font = _load_font(26, bold=True)
        sub_font = _load_font(15)
        node_font = _load_font(14)
        edge_font = _load_font(12)

        draw.text(
            (width // 2, 38),
            "HunarVerse AI — Module 7.8 Live Multimodal Conversation Engine",
            fill="#0F172A",
            font=title_font,
            anchor="mm",
        )
        draw.text(
            (width // 2, 68),
            "Persistent Multi-Dimensional Session -> Turn Detection -> Unified SpeechArbiter -> Sarvam Streaming",
            fill="#475569",
            font=sub_font,
            anchor="mm",
        )
        cx, y, size = width // 2, 140, (620, 62)
        for idx, (shape, label, fill, outline, edge_label) in enumerate(STEPS):
            _draw_node(draw, (cx, y), size, shape, label, fill, outline, node_font)
            if idx < len(STEPS) - 1:
                _draw_arrow(
                    draw,
                    (cx, y + size[1] // 2),
                    (cx, y + 124 - size[1] // 2),
                    edge_label,
                    edge_font,
                )
            y += 124
        image.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_p, p_p = generate_graph_7_8()
    print(f"Generated: {d_p.name}, {p_p.name}")
