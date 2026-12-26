"""Generate Module 4 execution workflow diagram (graph-4.dot and graph-4.png)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-4.dot"
PNG_PATH = GRAPHS_DIR / "graph-4.png"

DOT_SOURCE = """digraph HunarVerse_Module_4 {
    rankdir=TB;
    fontname="Segoe UI";
    labelloc="t";
    label="HunarVerse AI — Module 4 Multimodal Ingestion & Reference Evidence Extraction";
    node [fontname="Segoe UI", fontsize=10, penwidth=1.5];
    edge [fontname="Segoe UI", fontsize=9, color="#475569"];

    manifest [label="VideoProcessingInput (Module 3)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
    route [label="route_resource_modality()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
    plan [label="generate_extraction_plan()\\n+ build_capability_registry()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    validate [label="validate_extraction_plan()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];

    ext_text [label="extract_plain_text()\\nextract_markdown_structure()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    ext_img [label="evaluate_image_quality()\\npreprocess_image()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    ext_vid [label="sample_reference_frames()\\ndetect_duplicate_frames()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    ext_opt [label="PDF / Audio / Website\\n(Explicitly Unsupported if Optional Missing)", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];

    align [label="align_transcript_with_frames()\\nassociate_document_text_with_images()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
    feat [label="ReferenceFeatureState\\n+ extract_spatial_features()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
    cand [label="extract_procedural_candidates()\\n(UNVALIDATED_CANDIDATE)", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
    qual [label="build_source_artifact()\\nevaluate_evidence_quality()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    persist [label="IngestionRepository.persist_ingestion_artifacts()", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
    result [label="IngestionResult + SourceArtifacts (Module 5 Input)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];

    manifest -> route [label="resource_type"];
    route -> plan [label="route id"];
    plan -> validate [label="ExtractionPlan"];
    validate -> ext_text [label="text / markdown"];
    validate -> ext_img [label="image"];
    validate -> ext_vid [label="video / transcript_only"];
    validate -> ext_opt [label="optional missing"];
    ext_text -> qual [label="text blocks"];
    ext_img -> feat [label="ImageQualityMetadata"];
    ext_vid -> align [label="frames + transcript"];
    align -> feat [label="AlignedEvidenceGroup"];
    feat -> cand [label="ReferenceFeatureState"];
    qual -> cand [label="SourceArtifacts"];
    cand -> persist [label="atomic TX"];
    persist -> result [label="IngestionResult"];
}
"""


def render_graph_4_png(out_path: Path) -> Path:
    """
    Input:
        out_path (Path):
            Destination filesystem path for `docs/graphs/graph-4.png`.

    Processing:
        1. Create a 2000x1320 canvas depicting the actual Module 4 ingestion pipeline.
        2. Draw nodes with distinct shapes matching `graph-4.dot`.
        3. Connect stages with labeled data-flow arrows and save PNG.

    Output:
        Path:
            Filesystem path of the rendered PNG image.

    Edge Cases Considered:
        - Deterministic local fallback when Graphviz `dot` is unavailable on Windows.
    """
    width, height = 2000, 1320
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = _load_font(32, bold=True)
    sub_font = _load_font(18)
    node_font = _load_font(15)
    edge_font = _load_font(13)

    draw.text(
        (width // 2, 42),
        "HunarVerse AI — Module 4 Multimodal Ingestion & Evidence Extraction",
        fill="#0F172A",
        font=title_font,
        anchor="mm",
    )
    draw.text(
        (width // 2, 76),
        "Actual Implemented Data Flow: Manifest -> Planner -> Extractors -> Alignment -> Features -> Persistence",
        fill="#475569",
        font=sub_font,
        anchor="mm",
    )

    cx = width // 2
    _draw_node(
        draw,
        (cx, 150),
        (460, 60),
        "data",
        "VideoProcessingInput (from Module 3)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_node(
        draw,
        (cx, 270),
        (420, 82),
        "diamond",
        "route_resource_modality()\n+ generate_extraction_plan()",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (cx, 405),
        (400, 74),
        "diamond",
        "validate_extraction_plan()\n(Registry Allowlist)",
        "#FEF3C7",
        "#D97706",
        node_font,
    )

    # 4 Modality branches
    _draw_node(
        draw,
        (260, 565),
        (370, 74),
        "box",
        "extract_plain_text()\nextract_markdown_structure()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (740, 565),
        (370, 74),
        "box",
        "evaluate_image_quality()\npreprocess_image()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1240, 565),
        (390, 74),
        "box",
        "sample_reference_frames()\ndetect_duplicate_frames()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1730, 565),
        (390, 74),
        "error",
        "PDF / Audio / Website\n(UNSUPPORTED if optional absent)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )

    # Evidence pipeline
    _draw_node(
        draw,
        (cx, 735),
        (520, 72),
        "box",
        "align_transcript_with_frames()\nassociate_document_text_with_images()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (640, 880),
        (440, 70),
        "box",
        "ReferenceFeatureState\n+ extract_spatial_features()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (1360, 880),
        (440, 70),
        "box",
        "build_source_artifact()\nextract_procedural_candidates()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (cx, 1030),
        (520, 68),
        "external",
        "IngestionRepository.persist_ingestion_artifacts()\n(PostgreSQL: source_artifacts + ingestion_runs)",
        "#F1F5F9",
        "#475569",
        node_font,
    )
    _draw_node(
        draw,
        (cx, 1175),
        (520, 66),
        "data",
        "IngestionResult + SourceArtifacts\n(Ready for Module 5 Indexing)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )

    # Arrows
    _draw_arrow(draw, (cx, 180), (cx, 229), "manifest", edge_font)
    _draw_arrow(draw, (cx, 311), (cx, 368), "ExtractionPlan", edge_font)
    _draw_arrow(draw, (860, 442), (260, 528), "text / md", edge_font)
    _draw_arrow(draw, (930, 442), (740, 528), "image", edge_font)
    _draw_arrow(draw, (1070, 442), (1240, 528), "video / transcript", edge_font)
    _draw_arrow(draw, (1140, 442), (1730, 528), "optional missing", edge_font, color="#DC2626")

    _draw_arrow(draw, (260, 602), (820, 699), "text blocks", edge_font)
    _draw_arrow(draw, (740, 602), (920, 699), "frames + quality", edge_font)
    _draw_arrow(draw, (1240, 602), (1120, 699), "frames + transcript", edge_font)
    _draw_arrow(draw, (1730, 602), (1230, 699), "warnings", edge_font, color="#DC2626")

    _draw_arrow(draw, (920, 771), (640, 845), "AlignedEvidenceGroup", edge_font)
    _draw_arrow(draw, (1080, 771), (1360, 845), "SourceArtifacts", edge_font)
    _draw_arrow(draw, (640, 915), (900, 996), "features", edge_font)
    _draw_arrow(draw, (1360, 915), (1100, 996), "artifacts + candidates", edge_font)
    _draw_arrow(draw, (cx, 1064), (cx, 1142), "committed", edge_font)

    # Legend
    draw.rounded_rectangle(
        [60, 1235, 1940, 1300], radius=12, fill="#FFFFFF", outline="#CBD5E1", width=2
    )
    _draw_node(draw, (300, 1267), (170, 40), "box", "Function", "#DBEAFE", "#2563EB", edge_font)
    _draw_node(draw, (620, 1267), (170, 48), "diamond", "Decision", "#FEF3C7", "#D97706", edge_font)
    _draw_node(draw, (960, 1267), (190, 40), "data", "Contract / Output", "#E0E7FF", "#4F46E5", edge_font)
    _draw_node(draw, (1320, 1267), (200, 40), "error", "Unsupported / Warn", "#FEE2E2", "#DC2626", edge_font)
    _draw_node(draw, (1690, 1267), (210, 46), "external", "PostgreSQL", "#F1F5F9", "#475569", edge_font)

    image.save(out_path, format="PNG")
    return out_path


def generate_graph_4() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-4.dot`.
        2. Render `docs/graphs/graph-4.png` via Graphviz `dot` if installed,
           otherwise via Pillow.

    Output:
        tuple[Path, Path]:
            `(dot_path, png_path)`.

    Edge Cases Considered:
        - Creates parent directories automatically.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")
    dot_bin = shutil.which("dot")
    if dot_bin:
        subprocess.run([dot_bin, "-Tpng", str(DOT_PATH), "-o", str(PNG_PATH)], check=True)
    else:
        render_graph_4_png(PNG_PATH)
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_path, p_path = generate_graph_4()
    print(f"Generated DOT: {d_path}")
    print(f"Generated PNG: {p_path}")
