"""Generate Module 10 architecture diagram (docs/graphs/graph-10.dot & graph-10.png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-10.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-10.png"

DOT_SOURCE = """digraph HunarVerseModule10 {
  rankdir=TB;
  fontname="Segoe UI";
  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=11];

  flag [
    label="Feature Flag Gate\\nCOMPILER & DISCOVERY = false",
    fillcolor="#1e293b", fontcolor="white"
  ];
  parse [
    label="parse_learning_goal()\\nUnsafe check + Sarvam LLM JSON",
    fillcolor="#0369a1", fontcolor="white"
  ];
  ctx [
    label="extract_learner_context_snapshot()\\nRead-only M02 adapter",
    fillcolor="#065f46", fontcolor="white"
  ];
  mode [
    label="resolve_resource_acquisition_mode()\\nUSER / AUTONOMOUS / HYBRID",
    fillcolor="#0284c7", fontcolor="white"
  ];
  plan [
    label="generate_search_plan()\\nMax 8 deduped queries",
    fillcolor="#0284c7", fontcolor="white"
  ];
  exec [
    label="SearchExecutor.execute_search_plan()\\nSem=4, 10s timeout, 2 retries, 24h TTL, cap=30",
    fillcolor="#1d4ed8", fontcolor="white"
  ];
  norm [
    label="normalize_search_results()\\n+ deduplicate_resource_candidates()",
    fillcolor="#0f766e", fontcolor="white"
  ];
  filt [
    label="filter_resource_candidates()\\nSSRF + exclusion + URL guard",
    fillcolor="#0f766e", fontcolor="white"
  ];
  repo [
    label="DiscoveryRepository\\nLearner-scoped ResourceDiscoveryResult",
    fillcolor="#334155", fontcolor="white"
  ];

  flag -> parse [label="flags=true"];
  ctx -> parse [label="safe defaults"];
  parse -> mode [label="LearningGoal"];
  mode -> repo [label="USER_PROVIDED"];
  mode -> plan [label="AUTONOMOUS / HYBRID"];
  plan -> exec [label="SearchPlan"];
  exec -> norm [label="raw hits + stats"];
  norm -> filt [label="unique candidates"];
  filt -> repo [label="accepted + rejected"];
}
"""

STEPS = [
    ("Feature Flag Gate (COMPILER & DISCOVERY = false by default)", "#1e293b", "#38bdf8"),
    ("parse_learning_goal() + Safety Block + M02 LearnerContext Adapter", "#0369a1", "#7dd3fc"),
    ("resolve_resource_acquisition_mode() (USER / AUTONOMOUS / HYBRID)", "#0284c7", "#7dd3fc"),
    ("generate_search_plan() — Sarvam LLM (max 8 deduped queries)", "#0284c7", "#7dd3fc"),
    ("SearchExecutor — Tavily/YouTube/Local (10s, 2 retries, 24h TTL)", "#1d4ed8", "#93c5fd"),
    ("normalize_search_results() + deduplicate_resource_candidates()", "#0f766e", "#5eead4"),
    ("filter_resource_candidates() — SSRF, Scheme & Exclusion Guard", "#0f766e", "#5eead4"),
    ("DiscoveryRepository — Learner-Scoped ResourceDiscoveryResult -> M11", "#334155", "#cbd5e1"),
]


def generate_graph_10() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Graphviz DOT source to `docs/graphs/graph-10.dot`.
        2. Render PNG diagram to `docs/graphs/graph-10.png`.

    Output:
        tuple[Path, Path]: Paths to the generated DOT and PNG files.

    Edge Cases Considered:
        - Creates parent directories if missing and falls back to Pillow default font.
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
        "HunarVerse AI — Module 10 Goal Understanding & Resource Discovery",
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
    d_p, p_p = generate_graph_10()
    print(f"Generated: {d_p.name}, {p_p.name}")
