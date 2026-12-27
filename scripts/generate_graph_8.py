"""Generate function-level Graphviz diagram for Module 08 AMVE Skill Verification."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-8.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-8.png"

DOT_SOURCE = """digraph Module_08_AMVE {
    rankdir=TB;
    node [shape=box, style="rounded,filled", fillcolor="#1e293b", fontcolor="#f8fafc",
          color="#38bdf8", fontname="Segoe UI"];
    edge [color="#94a3b8", fontcolor="#cbd5e1", fontname="Segoe UI", fontsize=9];

    plan [label="VerificationStrategyPlanner.build_*_plan()\\n(Declarative VerificationPlan)"];
    val [label="validate_verification_plan()\\n(Allowlisted Ops, No eval/exec)"];
    cache [label="VerificationPlanCache\\n(Versioned Plan Reuse)"];
    perc [label="OpenCV Perception\\n(handwriting / circle features)"];
    exec [label="AMVEService.execute_plan()"];
    loss [label="evaluate_component_loss() + composite_loss()\\n(Coverage + NaN/Inf)"];
    crit [label="evaluate_constraint()\\n(Critical Failures Override Low Average Loss)"];
    loc [label="LocalizedSkillError + Annotations\\n(Camera SVG / Existing Voice)"];

    plan -> val -> cache -> exec;
    perc -> exec;
    exec -> loss;
    exec -> crit;
    loss -> loc;
    crit -> loc;
}
"""


def generate_graph_8() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write DOT graph source to `docs/graphs/graph-8.dot`.
        2. Render high-contrast PNG architecture flow diagram via Pillow.

    Output:
        tuple[Path, Path]: Generated `(dot_path, png_path)` tuple.

    Edge Cases Considered:
        - Creates parent directories automatically if missing.
    """
    DOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")

    steps = [
        ("1. Strategy Planning (Offline)", "VerificationStrategyPlanner -> VerificationPlan"),
        ("2. Safe DSL Validation", "validate_verification_plan() [Allowlist Only, NO eval/exec]"),
        ("3. Versioned Plan Cache", "VerificationPlanCache.put() / get()"),
        ("4. CPU OpenCV Perception", "handwriting_a_features() / circle_features()"),
        ("5. Loss & Critical Constraints", "evaluate_component_loss() + evaluate_constraint()"),
        ("6. Coverage & Verdict", "composite_loss() [Critical Failure Overrides Low Loss]"),
        ("7. Error Localization & Render", "LocalizedSkillError -> Camera SVG + Existing Voice"),
    ]
    w, h = 1100, 880
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    draw.text(
        (34, 24),
        "HunarVerse AI — Module 08 AMVE (Adaptive Multimodal Skill Verification Engine)",
        fill=(56, 189, 248),
        font=font,
    )
    y = 70
    for idx, (title, sub) in enumerate(steps):
        draw.rounded_rectangle(
            (60, y, w - 60, y + 78),
            radius=12,
            fill=(30, 41, 59),
            outline=(56, 189, 248),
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
    dp, pp = generate_graph_8()
    print(f"Generated: {dp.name}, {pp.name}")
