"""Generate Module 6 execution workflow diagram (graph-6.dot and graph-6.png)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-6.dot"
PNG_PATH = GRAPHS_DIR / "graph-6.png"

DOT_SOURCE = """digraph HunarVerse_Module_6 {
    rankdir=TB;
    fontname="Segoe UI";
    labelloc="t";
    label="HunarVerse AI — Module 6 Procedural Knowledge Graph & ExpectedState Pipeline";
    node [fontname="Segoe UI", fontsize=10, penwidth=1.5];
    edge [fontname="Segoe UI", fontsize=9, color="#475569"];

    ku [label="MultimodalKnowledgeUnits (Module 5)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
    prof [label="build_context_profile()\\n+ SchemaRegistry.validate_and_register()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
    res [label="resolve_entity_candidates()\\n+ normalize_entity_name()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
    build [label="build_procedural_graph_snapshot()\\nSkill -> Procedure -> Step -> Mistake", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
    es [label="build_expected_state_and_action_spec()\\nExpectedState + ActionSpec + Criteria", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
    dag [label="build_learning_dependency_graph()\\n+ detect_prerequisite_cycles()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
    neo [label="Neo4jGraphRepository.persist_snapshot()\\n(Parameterized Batch UNWIND)", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
    out [label="ProceduralGraphSnapshot + GraphChangeSet", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];

    ku -> prof [label="list[MultimodalKnowledgeUnit]"];
    prof -> res [label="ContextProfile"];
    res -> build [label="MERGE / CREATE_NEW"];
    build -> es [label="PracticalStep nodes"];
    es -> dag [label="REQUIRES edges"];
    dag -> neo [label="validated snapshot"];
    neo -> out [label="persisted"];
}
"""


def render_graph_6_png(out_path: Path) -> Path:
    """
    Input:
        out_path (Path):
            Destination path for `docs/graphs/graph-6.png`.

    Processing:
        1. Create a 1500x1100 canvas depicting actual Module 6 functions and data flow.
        2. Draw distinct shapes matching `graph-6.dot` and labeled arrows.
        3. Save image as PNG.

    Output:
        Path:
            Filesystem path of the rendered PNG diagram.

    Edge Cases Considered:
        - Deterministic local fallback when Graphviz `dot` is unavailable.
    """
    width, height = 1500, 1100
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = _load_font(28, bold=True)
    sub_font = _load_font(16)
    node_font = _load_font(15)
    edge_font = _load_font(13)

    draw.text(
        (width // 2, 40),
        "HunarVerse AI — Module 6 Procedural Knowledge Graph Pipeline",
        fill="#0F172A",
        font=title_font,
        anchor="mm",
    )
    draw.text(
        (width // 2, 72),
        "Context Profile -> Entity Resolution -> Procedural Graph -> ExpectedState -> DAG -> Neo4j",
        fill="#475569",
        font=sub_font,
        anchor="mm",
    )

    cx = width // 2
    steps = [
        (145, (490, 56), "data", "MultimodalKnowledgeUnits (Module 5)", "#E0E7FF", "#4F46E5", "knowledge_units"),
        (265, (520, 60), "box", "build_context_profile()\n+ SchemaRegistry.validate_and_register()", "#DBEAFE", "#2563EB", "ContextProfile"),
        (395, (490, 74), "diamond", "resolve_entity_candidates()\n(No false merges)", "#FEF3C7", "#D97706", "MERGE / CREATE_NEW"),
        (530, (550, 62), "box", "build_procedural_graph_snapshot()\nSkill -> Procedure -> Step -> Mistake", "#DCFCE7", "#16A34A", "PracticalSteps"),
        (660, (560, 62), "box", "build_expected_state_and_action_spec()\nExpectedState + ActionSpec + Criteria", "#DCFCE7", "#16A34A", "REQUIRES edges"),
        (790, (510, 76), "diamond", "build_learning_dependency_graph()\n+ detect_prerequisite_cycles()", "#FEF3C7", "#D97706", "validated snapshot"),
        (920, (540, 62), "external", "Neo4jGraphRepository.persist_snapshot()\n(Parameterized Batch UNWIND)", "#F1F5F9", "#475569", "persisted"),
        (1035, (520, 56), "data", "ProceduralGraphSnapshot + GraphChangeSet", "#E0E7FF", "#4F46E5", ""),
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


def generate_graph_6() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-6.dot`.
        2. Render `docs/graphs/graph-6.png` via Graphviz `dot` if installed, else Pillow.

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
        render_graph_6_png(PNG_PATH)
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    d_path, p_path = generate_graph_6()
    print(f"Generated DOT: {d_path}")
    print(f"Generated PNG: {p_path}")
