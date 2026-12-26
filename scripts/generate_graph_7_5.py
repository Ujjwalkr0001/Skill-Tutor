"""Generate Module 7.5 live PowerPoint AI Tutor MVP diagram (graph-7.5)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-7.5.dot"
PNG_PATH = GRAPHS_DIR / "graph-7.5.png"

STEPS = [
    ("data", "Live Browser Screen Capture\ngetDisplayMedia() + Canvas (2.5s auto-observe)", "#E0E7FF", "#4F46E5", "JPEG frame"),
    ("box", "extract_screen_observations()\nRapidOCR ONNX CPU + Toolbar Region Scoring", "#DBEAFE", "#2563EB", "ObservedState"),
    ("diamond", "compare_procedural_states()\nExpectedState vs ObservedState", "#FEF3C7", "#D97706", "VerificationResult"),
    ("box", "generate_tutor_feedback()\nSarvam LLM (sarvam-105b-conversations)", "#DCFCE7", "#16A34A", "1-sentence Hindi/EN"),
    ("external", "synthesize_sarvam_speech()\nSarvam Bulbul v3 TTS (bulbul:v3, priya)", "#F1F5F9", "#475569", "WAV base64"),
    ("data", "Browser Audio Playback + Live Activity Panel\n+ Step Progression on CORRECT", "#E0E7FF", "#4F46E5", ""),
]


def generate_graph_7_5() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-7.5.dot`.
        2. Render `docs/graphs/graph-7.5.png` via Graphviz `dot` if installed, else Pillow.

    Output:
        tuple[Path, Path]:
            `(dot_path, png_path)`.

    Edge Cases Considered:
        - Deterministic offline rendering when Graphviz `dot` is unavailable.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "digraph HunarVerse_Module_7_5 {",
        "    rankdir=TB;",
        '    fontname="Segoe UI";',
        '    labelloc="t";',
        '    label="HunarVerse AI — Module 7.5 Live PowerPoint AI Tutor MVP";',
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
        width, height = 1500, 180 + len(STEPS) * 130
        image = Image.new("RGB", (width, height), "#FFFFFF")
        draw = ImageDraw.Draw(image)
        title_font = _load_font(26, bold=True)
        sub_font = _load_font(15)
        node_font = _load_font(14)
        edge_font = _load_font(12)

        draw.text(
            (width // 2, 38),
            "HunarVerse AI — Module 7.5 Live PowerPoint AI Tutor MVP",
            fill="#0F172A",
            font=title_font,
            anchor="mm",
        )
        draw.text(
            (width // 2, 68),
            "Real PowerPoint Capture -> RapidOCR -> Expected vs Observed -> Sarvam LLM -> Bulbul v3 TTS",
            fill="#475569",
            font=sub_font,
            anchor="mm",
        )
        cx, y, size = width // 2, 145, (580, 62)
        for idx, (shape, label, fill, outline, edge_label) in enumerate(STEPS):
            _draw_node(draw, (cx, y), size, shape, label, fill, outline, node_font)
            if idx < len(STEPS) - 1:
                _draw_arrow(
                    draw,
                    (cx, y + size[1] // 2),
                    (cx, y + 130 - size[1] // 2),
                    edge_label,
                    edge_font,
                )
            y += 130
        image.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_p, p_p = generate_graph_7_5()
    print(f"Generated: {d_p.name}, {p_p.name}")
