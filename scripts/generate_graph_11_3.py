"""Generate Module 11.3 architecture diagram (docs/graphs/graph-11.3.dot & graph-11.3.png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-11.3.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-11.3.png"

DOT_SOURCE = """digraph HunarVerseModule11_3 {
  rankdir=TB;
  fontname="Segoe UI";
  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=11];

  flag [
    label="Feature Flags (default=false)\\nSARVAM_EMBEDDINGS / GRAPHRAG / DURABLE",
    fillcolor="#1e293b", fontcolor="white"
  ];
  emb [
    label="Existing SarvamEmbeddingProvider\\nembeddinggemma-2 (768-dim, LIVE VERIFIED)",
    fillcolor="#065f46", fontcolor="white"
  ];
  cache [
    label="VersionedEmbeddingCache\\n(provider, model, version, dim, sha256)",
    fillcolor="#0369a1", fontcolor="white"
  ];
  neo [
    label="expand_procedural_graph_bounded()\\nNeo4j AuraDB (BLOCKED: paused/unreachable)",
    fillcolor="#7c2d12", fontcolor="white"
  ];
  pg [
    label="NeonCurriculumStore (LIVE VERIFIED)\\n2-process restart + learner isolation",
    fillcolor="#065f46", fontcolor="white"
  ];

  flag -> emb -> cache -> pg;
  flag -> neo -> pg;
}
"""

STEPS = [
    ("Feature Flags (default=false): EMBEDDINGS / GRAPHRAG / DURABLE", "#1e293b", "#38bdf8"),
    ("Existing SarvamEmbeddingProvider — embeddinggemma-2 (768-dim LIVE)", "#065f46", "#34d399"),
    ("VersionedEmbeddingCache — Strict Model/Dim Compatibility Guard", "#0369a1", "#7dd3fc"),
    ("expand_procedural_graph_bounded() — Neo4j (BLOCKED: AuraDB paused)", "#7c2d12", "#fdba74"),
    ("NeonCurriculumStore — Durable JSONB (2-Process Restart LIVE OK)", "#065f46", "#34d399"),
]


def generate_graph_11_3() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Graphviz DOT source to `docs/graphs/graph-11.3.dot`.
        2. Render PNG architecture overview to `docs/graphs/graph-11.3.png`.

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
        "HunarVerse AI — Module 11.3 Sarvam Embeddings, GraphRAG & Neon",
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
    d_p, p_p = generate_graph_11_3()
    print(f"Generated: {d_p.name}, {p_p.name}")
