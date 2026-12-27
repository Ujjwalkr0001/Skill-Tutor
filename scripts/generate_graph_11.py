"""Generate Module 11 architecture diagram (docs/graphs/graph-11.dot & graph-11.png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-11.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-11.png"

DOT_SOURCE = """digraph HunarVerseModule11 {
  rankdir=TB;
  fontname="Segoe UI";
  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=11];

  in10 [
    label="Module 10 Output\\nResourceDiscoveryResult",
    fillcolor="#1e293b", fontcolor="white"
  ];
  eval [
    label="evaluate_resource_quality()\\n6 dimensions + mandatory gates",
    fillcolor="#0369a1", fontcolor="white"
  ];
  cls [
    label="classify_instructional_evidence()\\nProvenance + role tagging",
    fillcolor="#0369a1", fontcolor="white"
  ];
  disc [
    label="discover_competencies()\\nSarvam LLM structured extraction",
    fillcolor="#0284c7", fontcolor="white"
  ];
  cons [
    label="consolidate_competencies()\\nPreserve difficulty & conflicts",
    fillcolor="#0284c7", fontcolor="white"
  ];
  cov [
    label="analyze_curriculum_coverage()\\nConcept vs Demo vs Assessment",
    fillcolor="#0f766e", fontcolor="white"
  ];
  sup [
    label="M10 discover_supplementary_resources()\\nBounded gap-filling rounds",
    fillcolor="#7c2d12", fontcolor="white"
  ];
  dag [
    label="validate_prerequisite_graph()\\nNetworkX DAG + topological sort",
    fillcolor="#1d4ed8", fontcolor="white"
  ];
  plan [
    label="build_personalized_curriculum()\\nVerified mastery + diagnostic checks",
    fillcolor="#1d4ed8", fontcolor="white"
  ];
  repo [
    label="CurriculumRepository\\nPersonalizedCurriculumPlan -> M12",
    fillcolor="#334155", fontcolor="white"
  ];

  in10 -> eval -> cls -> disc -> cons -> cov;
  cov -> sup [label="missing demo/assessment"];
  sup -> eval [label="new unique hits"];
  cov -> dag [label="coverage ready / cap hit"];
  dag -> plan -> repo;
}
"""

STEPS = [
    ("Module 10 Input: ResourceDiscoveryResult (goals + candidates)", "#1e293b", "#38bdf8"),
    ("evaluate_resource_quality() — 6 Dimensions + Commercial/Dup Gates", "#0369a1", "#7dd3fc"),
    ("classify_instructional_evidence() — Roles & Source Provenance", "#0369a1", "#7dd3fc"),
    ("discover_competencies() — Sarvam LLM + consolidate_competencies()", "#0284c7", "#7dd3fc"),
    ("analyze_curriculum_coverage() -> Bounded M10 Supplementary Loop", "#0f766e", "#5eead4"),
    ("validate_prerequisite_graph() — NetworkX DAG Topological Sort", "#1d4ed8", "#93c5fd"),
    ("build_personalized_curriculum() — Modules/Lessons/Tasks/Steps", "#1d4ed8", "#93c5fd"),
    ("CurriculumRepository -> PersonalizedCurriculumPlan (for M12)", "#334155", "#cbd5e1"),
]


def generate_graph_11() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Graphviz DOT source to `docs/graphs/graph-11.dot`.
        2. Render PNG architecture overview to `docs/graphs/graph-11.png`.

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
        "HunarVerse AI — Module 11 Evaluation & Adaptive Curriculum Planning",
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
    d_p, p_p = generate_graph_11()
    print(f"Generated: {d_p.name}, {p_p.name}")
