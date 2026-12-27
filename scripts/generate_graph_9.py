"""Generate Module 09 architecture diagram (docs/graphs/graph-9.dot & graph-9.png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-9.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-9.png"

DOT_SOURCE = """digraph HunarVerseModule09 {
  rankdir=TB;
  fontname="Segoe UI";
  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=11];

  flag [
    label="Feature Flag Router\\nDYNAMIC_SKILL_GENERALIZATION_ENABLED=false",
    fillcolor="#1e293b", fontcolor="white"
  ];
  existing_hw [
    label="Protected: Handwriting & Circle\\nAMVE router + perception.py",
    fillcolor="#065f46", fontcolor="white"
  ];
  existing_dig [
    label="Protected: Digital Tutor & Voice\\nGemma 4 + WinOCR + Saaras + Bulbul",
    fillcolor="#065f46", fontcolor="white"
  ];
  disc [
    label="DynamicFeatureDiscoveryEngine\\nObjective -> FeatureRequirement[]",
    fillcolor="#0369a1", fontcolor="white"
  ];
  dag [
    label="build_feature_dependency_graph()\\nTyped DAG + cycle check",
    fillcolor="#0369a1", fontcolor="white"
  ];
  cap [
    label="CapabilityRegistry + GapAnalyzer\\nExact capability matching",
    fillcolor="#0284c7", fontcolor="white"
  ];
  prop [
    label="build_expansion_proposals()\\nOffline NOT_APPROVED proposals",
    fillcolor="#7c2d12", fontcolor="white"
  ];
  pipe [
    label="generate_perception_pipeline()\\nCPU OpenCV tool composition",
    fillcolor="#0284c7", fontcolor="white"
  ];
  math [
    label="generate_mathematical_strategy()\\nM08 VerificationPlan & Loss DSL",
    fillcolor="#0284c7", fontcolor="white"
  ];
  val [
    label="validate_generalized_bundle()\\nAllowlist + budget + DSL check",
    fillcolor="#0f766e", fontcolor="white"
  ];
  cache [
    label="GeneralizedPlanCache\\nVersioned per-learner cache",
    fillcolor="#334155", fontcolor="white"
  ];
  exec [
    label="execute_perception_pipeline()\\nBounded CPU OpenCV execution",
    fillcolor="#1d4ed8", fontcolor="white"
  ];
  amve [
    label="Frozen M08 AMVEService.execute_plan()\\nCritical override + loss",
    fillcolor="#065f46", fontcolor="white"
  ];
  out [
    label="SVG Annotations + Existing Voice\\n(Suppressed in SHADOW mode)",
    fillcolor="#1e3a8a", fontcolor="white"
  ];

  flag -> existing_hw [label="known skill / flag=false"];
  flag -> existing_dig [label="screen-share"];
  flag -> disc [label="unfamiliar skill / flag=true"];
  disc -> dag [label="FeatureRequirement[]"];
  dag -> cap [label="valid DAG"];
  cap -> prop [label="missing/unobservable"];
  cap -> pipe [label="supported tools"];
  cap -> math [label="supported metrics"];
  pipe -> val;
  math -> val;
  val -> cache [label="validated bundle"];
  cache -> exec [label="camera RGB frame"];
  exec -> amve [label="observed_features"];
  amve -> out [label="SkillVerificationResult"];
}
"""

STEPS = [
    ("Feature Flag Router (DYNAMIC_SKILL_GENERALIZATION_ENABLED=false)", "#1e293b", "#38bdf8"),
    ("Protected Routes: Handwriting (M08) + Digital/Voice (M07.5-7.11)", "#065f46", "#34d399"),
    ("DynamicFeatureDiscoveryEngine -> FeatureDependencyGraph (DAG)", "#0369a1", "#7dd3fc"),
    ("CapabilityRegistry + GapAnalyzer -> NOT_APPROVED Expansion Proposals", "#0284c7", "#7dd3fc"),
    ("generate_perception_pipeline() + generate_mathematical_strategy()", "#0284c7", "#7dd3fc"),
    ("validate_generalized_bundle() -> GeneralizedPlanCache (Versioned)", "#0f766e", "#5eead4"),
    ("execute_perception_pipeline() -> Frozen AMVEService.execute_plan()", "#1d4ed8", "#93c5fd"),
    ("Localized SVG Annotations + Existing Voice (Shadow-Suppressed)", "#1e3a8a", "#93c5fd"),
]


def generate_graph_9() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Graphviz DOT source to `docs/graphs/graph-9.dot`.
        2. Render readable PNG architecture overview to `docs/graphs/graph-9.png`.

    Output:
        tuple[Path, Path]: Paths to the generated DOT and PNG files.

    Edge Cases Considered:
        - Creates parent directory if missing and uses Pillow default font fallback.
    """
    DOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")

    width, height = 1040, 100 + len(STEPS) * 98
    img = Image.new("RGB", (width, height), (11, 18, 32))
    draw = ImageDraw.Draw(img)
    try:
        font_title = ImageFont.truetype("arial.ttf", 24)
        font_body = ImageFont.truetype("arial.ttf", 17)
    except OSError:
        font_title = ImageFont.load_default()
        font_body = ImageFont.load_default()

    draw.text(
        (40, 26),
        "HunarVerse AI — Module 09 Dynamic Skill Generalization Architecture",
        fill=(226, 232, 240),
        font=font_title,
    )

    y = 84
    for idx, (label, fill, border) in enumerate(STEPS):
        draw.rounded_rectangle(
            [(60, y), (width - 60, y + 64)],
            radius=12,
            fill=fill,
            outline=border,
            width=3,
        )
        draw.text((88, y + 21), label, fill=(248, 250, 252), font=font_body)
        if idx < len(STEPS) - 1:
            mid = width // 2
            draw.line([(mid, y + 64), (mid, y + 98)], fill=(148, 163, 184), width=3)
            draw.polygon(
                [(mid - 7, y + 88), (mid + 7, y + 88), (mid, y + 98)],
                fill=(148, 163, 184),
            )
        y += 98

    img.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_p, p_p = generate_graph_9()
    print(f"Generated: {d_p.name}, {p_p.name}")
