"""Generate Module 7 execution workflow diagrams (graph-7 and focused sub-diagrams)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"


def _render_flow_png(
    out_path: Path,
    title: str,
    subtitle: str,
    steps: list[tuple[str, str, str, str, str]],
) -> Path:
    """
    Input:
        out_path (Path):
            Destination PNG path.
        title (str):
            Diagram title text.
        subtitle (str):
            Diagram subtitle text.
        steps (list[tuple[str, str, str, str, str]]):
            Ordered `(shape, label, fill, outline, edge_label)` tuples.

    Processing:
        1. Create a vertically stacked Pillow flow diagram matching the DOT graph.
        2. Save the PNG image to `out_path`.

    Output:
        Path:
            Path of the generated PNG file.

    Edge Cases Considered:
        - Adapts canvas height dynamically based on step count.
    """
    width = 1500
    height = 180 + len(steps) * 130
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = _load_font(26, bold=True)
    sub_font = _load_font(15)
    node_font = _load_font(14)
    edge_font = _load_font(12)

    draw.text((width // 2, 38), title, fill="#0F172A", font=title_font, anchor="mm")
    draw.text((width // 2, 68), subtitle, fill="#475569", font=sub_font, anchor="mm")

    cx = width // 2
    y = 140
    box_size = (560, 62)
    for idx, (shape, label, fill, outline, edge_label) in enumerate(steps):
        _draw_node(draw, (cx, y), box_size, shape, label, fill, outline, node_font)
        if idx < len(steps) - 1:
            _draw_arrow(
                draw,
                (cx, y + box_size[1] // 2),
                (cx, y + 130 - box_size[1] // 2),
                edge_label,
                edge_font,
            )
        y += 130

    image.save(out_path, format="PNG")
    return out_path


def _emit_diagram(
    stem: str,
    title: str,
    subtitle: str,
    steps: list[tuple[str, str, str, str, str]],
) -> tuple[Path, Path]:
    """
    Input:
        stem (str):
            Base filename stem (e.g., `graph-7`).
        title (str):
            Diagram title.
        subtitle (str):
            Diagram subtitle.
        steps (list[tuple[str, str, str, str, str]]):
            Ordered node specifications.

    Processing:
        1. Emit Graphviz `.dot` source file.
        2. Render `.png` via Graphviz `dot` if available, else Pillow fallback.

    Output:
        tuple[Path, Path]:
            `(dot_path, png_path)`.

    Edge Cases Considered:
        - Ensures `docs/graphs` exists before writing.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    dot_path = GRAPHS_DIR / f"{stem}.dot"
    png_path = GRAPHS_DIR / f"{stem}.png"

    lines = [
        f"digraph {stem.replace('-', '_')} {{",
        "    rankdir=TB;",
        '    fontname="Segoe UI";',
        '    labelloc="t";',
        f'    label="{title}";',
    ]
    for i, (_shape, label, fill, outline, _edge) in enumerate(steps):
        safe_label = label.replace('"', '\\"').replace("\n", "\\n")
        lines.append(
            f'    n{i} [label="{safe_label}", shape=box, style="rounded,filled", '
            f'fillcolor="{fill}", color="{outline}"];'
        )
    for i in range(len(steps) - 1):
        edge = steps[i][4].replace('"', '\\"')
        lines.append(f'    n{i} -> n{i + 1} [label="{edge}"];')
    lines.append("}")
    dot_path.write_text("\n".join(lines), encoding="utf-8")

    dot_bin = shutil.which("dot")
    if dot_bin:
        subprocess.run([dot_bin, "-Tpng", str(dot_path), "-o", str(png_path)], check=True)
    else:
        _render_flow_png(png_path, title, subtitle, steps)
    return dot_path, png_path


def generate_all_graph_7() -> list[tuple[Path, Path]]:
    """
    Input:
        None.

    Processing:
        1. Generate main `graph-7` diagram and 6 focused Module 7 sub-diagrams.

    Output:
        list[tuple[Path, Path]]:
            List of `(dot_path, png_path)` pairs written to `docs/graphs/`.

    Edge Cases Considered:
        - Deterministic offline rendering when Graphviz `dot` binary is absent.
    """
    diagrams = [
        (
            "graph-7",
            "HunarVerse AI — Module 7 Vector Store & Curriculum Pipeline",
            "VectorStoreProvider Abstraction + Personalized Curriculum & Adaptive Pacing",
            [
                ("data", "Module 5 KnowledgeUnits & Module 6 GraphSnapshot", "#E0E7FF", "#4F46E5", "inputs"),
                ("box", "VectorStoreProvider (Mock / FAISS / Neon pgvector)\n+ Tenant Filter", "#DBEAFE", "#2563EB", "vectors"),
                ("box", "analyze_goal_competencies()\n+ build_learner_curriculum_context()", "#DCFCE7", "#16A34A", "competencies"),
                ("diamond", "sequence_competencies() (NetworkX DAG)\n+ Priority Heuristic", "#FEF3C7", "#D97706", "ordered"),
                ("box", "generate_curriculum_from_graph()\nModule -> Lesson -> Task -> StepRef", "#DCFCE7", "#16A34A", "curriculum"),
                ("external", "CurriculumRepository.persist_curriculum()\n(Neon PostgreSQL)", "#F1F5F9", "#475569", "versioned"),
                ("data", "Curriculum + LessonContextBundle + PaceDecision", "#E0E7FF", "#4F46E5", ""),
            ],
        ),
        (
            "graph-7-vector-migration",
            "Module 7 — FAISS to pgvector Migration Workflow",
            "Resumable, Idempotent, Dry-Run Safe (Source FAISS Preserved)",
            [
                ("data", "load_existing_faiss_embeddings()", "#E0E7FF", "#4F46E5", "VectorRecords"),
                ("diamond", "Dimension & Model Compatibility Check", "#FEF3C7", "#D97706", "valid"),
                ("box", "prepare_migration_batch()\n+ migrate_vector_batch()", "#DBEAFE", "#2563EB", "batched"),
                ("box", "validate_migrated_vectors()\n+ compare_provider_retrieval()", "#DCFCE7", "#16A34A", "verified"),
                ("data", "publish_vector_store_configuration()\n(Rollback Pointer Saved)", "#E0E7FF", "#4F46E5", ""),
            ],
        ),
        (
            "graph-7-vector-retrieval",
            "Module 7 — Tenant-Isolated Vector Retrieval",
            "Mandatory Backend Filter Construction",
            [
                ("data", "Authenticated Learner + Goal ID + Query", "#E0E7FF", "#4F46E5", "auth context"),
                ("box", "build_mandatory_tenant_filter()\n(learner_id, goal_id, is_active=True)", "#DBEAFE", "#2563EB", "VectorFilter"),
                ("external", "VectorStoreProvider.search_vectors()", "#F1F5F9", "#475569", "hits"),
                ("data", "PostgreSQL Ownership Validation -> Hits", "#DCFCE7", "#16A34A", ""),
            ],
        ),
        (
            "graph-7-curriculum-generation",
            "Module 7 — Source-Grounded Curriculum Generation",
            "Cross-Modal ExpectedState & ActionSpecification Linking",
            [
                ("data", "ProceduralGraphSnapshot (Module 6)", "#E0E7FF", "#4F46E5", "nodes & edges"),
                ("box", "analyze_goal_competencies() + CoverageReport", "#DBEAFE", "#2563EB", "competencies"),
                ("box", "generate_curriculum_from_graph()\n+ _build_step_references()", "#DCFCE7", "#16A34A", "hierarchy"),
                ("diamond", "validate_curriculum()\n(Sequence, Prereqs, Provenance)", "#FEF3C7", "#D97706", "validated"),
                ("data", "Versioned Curriculum Aggregate", "#E0E7FF", "#4F46E5", ""),
            ],
        ),
        (
            "graph-7-learning-path",
            "Module 7 — Prerequisite Learning Path Sequencing",
            "NetworkX Lexicographical Topological Sort",
            [
                ("data", "Competencies + REQUIRES Edges", "#E0E7FF", "#4F46E5", "graph input"),
                ("box", "compute_competency_priority()", "#DBEAFE", "#2563EB", "weights"),
                ("diamond", "nx.lexicographical_topological_sort()\n(Cycle Fallback)", "#FEF3C7", "#D97706", "ordered"),
                ("data", "Sequenced LearningModules & Lessons", "#DCFCE7", "#16A34A", ""),
            ],
        ),
        (
            "graph-7-adaptive-pace",
            "Module 7 — Adaptive Pace & Assistance Fading",
            "Mistake-Aware Scaffolding & Low-Bandwidth Support",
            [
                ("data", "LearningPaceContext (Signals + Requests)", "#E0E7FF", "#4F46E5", "signals"),
                ("diamond", "evaluate_adaptive_pace()\n(REMEDIATE / SLOW / ACCELERATE / MAINTAIN)", "#FEF3C7", "#D97706", "decision"),
                ("box", "build_remediation_plan() (if struggling)", "#DBEAFE", "#2563EB", "persisted"),
                ("data", "PaceDecision + LearnerPaceStateRecord", "#DCFCE7", "#16A34A", ""),
            ],
        ),
        (
            "graph-7-incremental-revision",
            "Module 7 — Incremental Curriculum Revision",
            "Preserves Unaffected Modules on GraphChangeSet",
            [
                ("data", "Active Curriculum + LearningPathReviseRequest", "#E0E7FF", "#4F46E5", "delta"),
                ("box", "revise_curriculum_incrementally()\n(Annotate Updated/Invalidated Only)", "#DBEAFE", "#2563EB", "v+1"),
                ("external", "CurriculumRepository.persist_curriculum()\n+ SUPERSEDED Previous", "#F1F5F9", "#475569", "committed"),
                ("data", "Curriculum v(N+1) + CurriculumChangeSet", "#E0E7FF", "#4F46E5", ""),
            ],
        ),
    ]
    return [_emit_diagram(*d) for d in diagrams]


if __name__ == "__main__":
    results = generate_all_graph_7()
    for dot_p, png_p in results:
        print(f"Generated: {dot_p.name}, {png_p.name}")
