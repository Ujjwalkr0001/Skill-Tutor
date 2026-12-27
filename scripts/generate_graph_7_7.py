"""Generate Module 7.7 universal real-time proactive tutor architecture diagram."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-7.7.dot"
PNG_PATH = GRAPHS_DIR / "graph-7.7.png"

STEPS = [
    ("data", "MediaSourceAdapter (Desktop / Mobile / Browser / Camera / Replay)\n-> VisualFrame", "#E0E7FF", "#4F46E5", "frames"),
    ("box", "Layer 1: FastPerceptionLayer + AdaptiveFrameSampler\n(< 15ms motion/diff actionness gate)", "#DBEAFE", "#2563EB", "change events"),
    ("box", "Layer 2: CapabilityRegistry + Semantic Perception\n(RapidOCR / Geometry -> UniversalObservedState)", "#DBEAFE", "#2563EB", "RealtimeEventBus"),
    ("diamond", "StateStabilizer (Hysteresis) + StateTransitionDetector\n(Causal, rejects out-of-order)", "#FEF3C7", "#D97706", "StateTransition"),
    ("box", "ActionLifecycleManager + detect_action_completion()\n(Decouples lifecycle from correctness)", "#DCFCE7", "#16A34A", "CompletionResult"),
    ("diamond", "verify_temporal_action() + DeviationDetector\n(Grace window + Self-Correction Cancel)", "#FEF3C7", "#D97706", "Verification"),
    ("box", "evaluate_intervention_policy() + InterventionScheduler\n(Pre-speech revalidation + silence/dedup)", "#DCFCE7", "#16A34A", "approved decision"),
    ("external", "TurnManager + PreemptiveResponseManager\n+ Sarvam Streaming (Saaras v4 / Bulbul v4-flash)", "#F1F5F9", "#475569", "audio"),
    ("data", "Proactive Speech Playback & Barge-In Generation Gate", "#E0E7FF", "#4F46E5", ""),
]


def generate_graph_7_7() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-7.7.dot`.
        2. Render `docs/graphs/graph-7.7.png` via Graphviz `dot` if installed, else Pillow.

    Output:
        tuple[Path, Path]:
            `(dot_path, png_path)`.

    Edge Cases Considered:
        - Deterministic offline rendering when Graphviz `dot` binary is absent.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "digraph HunarVerse_Module_7_7 {",
        "    rankdir=TB;",
        '    fontname="Segoe UI";',
        '    labelloc="t";',
        '    label="HunarVerse AI — Module 7.7 Universal Real-Time Proactive Tutor";',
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
        width, height = 1500, 170 + len(STEPS) * 118
        image = Image.new("RGB", (width, height), "#FFFFFF")
        draw = ImageDraw.Draw(image)
        title_font = _load_font(26, bold=True)
        sub_font = _load_font(15)
        node_font = _load_font(14)
        edge_font = _load_font(12)

        draw.text(
            (width // 2, 38),
            "HunarVerse AI — Module 7.7 Universal Real-Time Proactive Tutor",
            fill="#0F172A",
            font=title_font,
            anchor="mm",
        )
        draw.text(
            (width // 2, 68),
            "Device- & Skill-Independent | Causal Online Action Understanding | Silence-Aware Intervention",
            fill="#475569",
            font=sub_font,
            anchor="mm",
        )
        cx, y, size = width // 2, 138, (640, 62)
        for idx, (shape, label, fill, outline, edge_label) in enumerate(STEPS):
            _draw_node(draw, (cx, y), size, shape, label, fill, outline, node_font)
            if idx < len(STEPS) - 1:
                _draw_arrow(
                    draw,
                    (cx, y + size[1] // 2),
                    (cx, y + 118 - size[1] // 2),
                    edge_label,
                    edge_font,
                )
            y += 118
        image.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_p, p_p = generate_graph_7_7()
    print(f"Generated: {d_p.name}, {p_p.name}")
