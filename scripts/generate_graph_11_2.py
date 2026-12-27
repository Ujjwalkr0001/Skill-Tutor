"""Generate Module 11.2 architecture diagram (docs/graphs/graph-11.2.dot & graph-11.2.png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-11.2.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-11.2.png"

DOT_SOURCE = """digraph HunarVerseModule11_2 {
  rankdir=TB;
  fontname="Segoe UI";
  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=11];

  flag [
    label="Feature Flag\\nMULTIMODAL_RESOURCE_INTEGRATION_ENABLED=false",
    fillcolor="#1e293b", fontcolor="white"
  ];
  mime [
    label="detect_mime_from_bytes()\\nMagic-byte signature check",
    fillcolor="#0369a1", fontcolor="white"
  ];
  m03 [
    label="Existing Module 03\\nLocalStorageProvider + VideoProcessingInput",
    fillcolor="#065f46", fontcolor="white"
  ];
  m04 [
    label="Existing Module 04\\nexecute_ingestion_pipeline() + FFmpeg",
    fillcolor="#065f46", fontcolor="white"
  ];
  wav [
    label="WAV stdlib wave inspector\\nDuration + sample_rate + channels",
    fillcolor="#0284c7", fontcolor="white"
  ];
  pdf [
    label="PDF Honest Gate\\nPARTIALLY_ACQUIRED if pypdf absent",
    fillcolor="#7c2d12", fontcolor="white"
  ];
  m05 [
    label="Existing Module 05\\ncreate_knowledge_chunks() + build_multimodal_knowledge_unit()",
    fillcolor="#065f46", fontcolor="white"
  ];
  yt [
    label="handle_metadata_only_url()\\nMETADATA_ONLY + trigger M10 supplementary",
    fillcolor="#7c2d12", fontcolor="white"
  ];

  flag -> mime -> m03 -> m04 -> m05;
  m03 -> wav;
  m03 -> pdf;
  flag -> yt;
}
"""

STEPS = [
    ("Feature Flag (MULTIMODAL_RESOURCE_INTEGRATION_ENABLED=false)", "#1e293b", "#38bdf8"),
    ("detect_mime_from_bytes() — Real Magic-Byte Signatures", "#0369a1", "#7dd3fc"),
    ("Existing M03: LocalStorageProvider + VideoProcessingInput", "#065f46", "#34d399"),
    ("Existing M04: execute_ingestion_pipeline() + Real FFmpeg", "#065f46", "#34d399"),
    ("WAV stdlib Metadata | Honest PDF Gate | YouTube METADATA_ONLY", "#0284c7", "#7dd3fc"),
    ("Existing M05: create_knowledge_chunks() + MultimodalKnowledgeUnit", "#065f46", "#34d399"),
]


def generate_graph_11_2() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Graphviz DOT source to `docs/graphs/graph-11.2.dot`.
        2. Render PNG architecture overview to `docs/graphs/graph-11.2.png`.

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
        "HunarVerse AI — Module 11.2 Multimodal M03/M04/M05 Integration",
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
    d_p, p_p = generate_graph_11_2()
    print(f"Generated: {d_p.name}, {p_p.name}")
