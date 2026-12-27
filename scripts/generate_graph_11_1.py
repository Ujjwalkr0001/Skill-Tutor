"""Generate Module 11.1 architecture diagram (docs/graphs/graph-11.1.dot & graph-11.1.png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-11.1.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-11.1.png"

DOT_SOURCE = """digraph HunarVerseModule11_1 {
  rankdir=TB;
  fontname="Segoe UI";
  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=11];

  in10 [label="Module 10 Output\\nResourceDiscoveryResult", fillcolor="#1e293b", fontcolor="white"];
  rank [
    label="rank_resource_semantically()\\nStem + Synonym + Char 3-gram + Review Band",
    fillcolor="#0369a1", fontcolor="white"
  ];
  acq [
    label="acquire_authorized_content()\\nSSRF guard + YouTube METADATA_ONLY",
    fillcolor="#0284c7", fontcolor="white"
  ];
  ku [
    label="chunk_acquired_content_to_knowledge_units()\\nSHA-256 ku_* IDs",
    fillcolor="#0f766e", fontcolor="white"
  ];
  ev [
    label="classify_instructional_evidence()\\nDISCOVERY_METADATA vs INGESTED_CONTENT",
    fillcolor="#0f766e", fontcolor="white"
  ];
  comp [
    label="discover_competencies() + consolidate()\\nSarvam LLM + Provenance",
    fillcolor="#1d4ed8", fontcolor="white"
  ];
  cov [
    label="analyze_curriculum_coverage()\\n+ Iterative Supplementary Rounds",
    fillcolor="#7c2d12", fontcolor="white"
  ];
  hier [
    label="group_lessons_hierarchically()\\nDAG Depth -> Phase 1/2/3 Modules",
    fillcolor="#1d4ed8", fontcolor="white"
  ];
  rdy [
    label="evaluate_curriculum_readiness()\\n5 Independent Honest Dimensions",
    fillcolor="#065f46", fontcolor="white"
  ];

  in10 -> rank -> acq -> ku -> ev -> comp -> cov -> hier -> rdy;
  cov -> rank [label="supplementary round"];
}
"""

STEPS = [
    ("M10 Input: ResourceDiscoveryResult (flags disabled by default)", "#1e293b", "#38bdf8"),
    ("rank_resource_semantically() — Stem/Synonym/3-gram + Review Band", "#0369a1", "#7dd3fc"),
    ("acquire_authorized_content() — Safe Fetch / YouTube METADATA_ONLY", "#0284c7", "#7dd3fc"),
    ("chunk_acquired_content_to_knowledge_units() — SHA-256 Provenance", "#0f766e", "#5eead4"),
    ("classify_instructional_evidence() — METADATA vs INGESTED Levels", "#0f766e", "#5eead4"),
    ("discover_competencies() + Iterative M10 Supplementary Rounds", "#7c2d12", "#fdba74"),
    ("group_lessons_hierarchically() — Prerequisite Depth Phases", "#1d4ed8", "#93c5fd"),
    ("evaluate_curriculum_readiness() — 5 Independent Honest Dimensions", "#065f46", "#34d399"),
]


def generate_graph_11_1() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Graphviz DOT source to `docs/graphs/graph-11.1.dot`.
        2. Render PNG architecture overview to `docs/graphs/graph-11.1.png`.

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
        "HunarVerse AI — Module 11.1 Source-Grounded Curriculum Refinement",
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
    d_p, p_p = generate_graph_11_1()
    print(f"Generated: {d_p.name}, {p_p.name}")
