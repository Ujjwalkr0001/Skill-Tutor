"""Generate Module 5 execution workflow diagram (graph-5.dot and graph-5.png)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-5.dot"
PNG_PATH = GRAPHS_DIR / "graph-5.png"

DOT_SOURCE = """digraph HunarVerse_Module_5 {
    rankdir=TB;
    fontname="Segoe UI";
    labelloc="t";
    label="HunarVerse AI — Module 5 Multimodal Knowledge Processing & FAISS Indexing";
    node [fontname="Segoe UI", fontsize=10, penwidth=1.5];
    edge [fontname="Segoe UI", fontsize=9, color="#475569"];

    src [label="SourceArtifacts (Module 4)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
    norm [label="normalize_source_artifact()\\n+ normalize_text()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    chunk [label="create_knowledge_chunks()\\n+ enrich_chunk_context()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    build [label="build_multimodal_knowledge_unit()\\n+ build_verification_evidence_metadata()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
    dup [label="detect_exact_duplicates()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
    emb [label="generate_embeddings()\\n+ normalize_embeddings()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    contra [label="detect_potential_contradictions()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
    faiss [label="build_and_publish_faiss_index()\\n(Atomic IndexFlatIP)", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
    db [label="KnowledgeRepository.persist_knowledge_batch()\\n(knowledge_units + manifests + change_sets)", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
    out [label="KnowledgeProcessingResult + KnowledgeChangeSet", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];

    src -> norm [label="list[SourceArtifact]"];
    norm -> chunk [label="normalized text"];
    chunk -> build [label="KnowledgeChunk[]"];
    build -> dup [label="new vs existing units"];
    dup -> emb [label="all active units"];
    emb -> contra [label="L2-normalized vectors"];
    contra -> faiss [label="unit_ids + vectors"];
    faiss -> db [label="IndexManifest"];
    db -> out [label="committed"];
}
"""


def render_graph_5_png(out_path: Path) -> Path:
    """
    Input:
        out_path (Path):
            Destination filesystem path for `docs/graphs/graph-5.png`.

    Processing:
        1. Create a 1600x1320 canvas depicting the actual Module 5 pipeline.
        2. Render distinct shapes matching `graph-5.dot` with labeled data-flow arrows.
        3. Save image as PNG.

    Output:
        Path:
            Filesystem path of the rendered PNG image.

    Edge Cases Considered:
        - Deterministic local fallback when Graphviz `dot` is unavailable.
    """
    width, height = 1600, 1320
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = _load_font(30, bold=True)
    sub_font = _load_font(17)
    node_font = _load_font(15)
    edge_font = _load_font(13)

    draw.text(
        (width // 2, 42),
        "HunarVerse AI — Module 5 Knowledge Processing & FAISS Indexing",
        fill="#0F172A",
        font=title_font,
        anchor="mm",
    )
    draw.text(
        (width // 2, 76),
        "Actual Implemented Data Flow: SourceArtifacts -> Normalization -> Chunking -> Units -> Quality -> FAISS -> ChangeSet",
        fill="#475569",
        font=sub_font,
        anchor="mm",
    )

    cx = width // 2
    steps = [
        (145, (480, 56), "data", "SourceArtifacts (from Module 4)", "#E0E7FF", "#4F46E5", "list[SourceArtifact]"),
        (260, (480, 58), "box", "normalize_source_artifact() + normalize_text()", "#DBEAFE", "#2563EB", "normalized text"),
        (375, (500, 58), "box", "create_knowledge_chunks() + enrich_chunk_context()", "#DBEAFE", "#2563EB", "KnowledgeChunk[]"),
        (490, (560, 60), "box", "build_multimodal_knowledge_unit()\n+ build_verification_evidence_metadata()", "#DCFCE7", "#16A34A", "new vs existing"),
        (615, (460, 74), "diamond", "detect_exact_duplicates()\n(SHA-256 content_hash)", "#FEF3C7", "#D97706", "all active units"),
        (745, (500, 58), "box", "generate_embeddings() + normalize_embeddings()", "#DBEAFE", "#2563EB", "L2 float32 matrix"),
        (865, (500, 74), "diamond", "detect_potential_contradictions()\n(negation & numeric diffs)", "#FEF3C7", "#D97706", "unit_ids + vectors"),
        (990, (560, 60), "external", "build_and_publish_faiss_index() (Atomic IndexFlatIP)", "#F1F5F9", "#475569", "IndexManifest"),
        (1105, (600, 60), "external", "KnowledgeRepository.persist_knowledge_batch()\n(knowledge_units + index_manifests + change_sets)", "#F1F5F9", "#475569", "committed"),
        (1225, (540, 58), "data", "KnowledgeProcessingResult + KnowledgeChangeSet", "#E0E7FF", "#4F46E5", ""),
    ]

    for idx, (y, size, shape, label, fill, outline, edge_label) in enumerate(steps):
        _draw_node(draw, (cx, y), size, shape, label, fill, outline, node_font)
        if idx < len(steps) - 1:
            ny, nsize, _, _, _, _, _ = steps[idx + 1]
            _draw_arrow(
                draw,
                (cx, y + size[1] // 2),
                (cx, ny - nsize[1] // 2),
                edge_label,
                edge_font,
            )

    image.save(out_path, format="PNG")
    return out_path


def generate_graph_5() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-5.dot`.
        2. Render `docs/graphs/graph-5.png` via Graphviz `dot` if installed,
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
        render_graph_5_png(PNG_PATH)
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_path, p_path = generate_graph_5()
    print(f"Generated DOT: {d_path}")
    print(f"Generated PNG: {p_path}")
