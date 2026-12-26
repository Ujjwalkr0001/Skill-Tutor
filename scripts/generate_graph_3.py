"""Generate Module 3 execution workflow diagrams (graph-3 and graph-3-a..g)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"


@dataclass(frozen=True)
class FlowStep:
    """Single node inside a linear or branching workflow diagram."""

    node_id: str
    label: str
    shape: str
    fill: str
    outline: str
    edge_label: str = ""


@dataclass(frozen=True)
class WorkflowSpec:
    """Specification for a single Module 3 workflow diagram."""

    stem: str
    title: str
    subtitle: str
    steps: list[FlowStep]


def _make_workflow_specs() -> list[WorkflowSpec]:
    """
    Input:
        None.

    Processing:
        1. Build typed WorkflowSpec entries for `graph-3-a` through `graph-3-g`
           using actual implemented Module 3 function names.

    Output:
        list[WorkflowSpec]:
            List of all 7 individual workflow specifications.

    Edge Cases Considered:
        - Every node matches an implemented function, decision, data model, or store.
    """
    return [
        WorkflowSpec(
            stem="graph-3-a",
            title="Workflow 3-A — File Upload Workflow",
            subtitle="Streaming upload, signature check, dedup, FFprobe, and ingestion job",
            steps=[
                FlowStep("a1", "upload_resource_file()", "box", "#DBEAFE", "#2563EB", "UploadFile stream"),
                FlowStep("a2", "validate_learning_goal_access()", "diamond", "#FEF3C7", "#D97706", "owned goal"),
                FlowStep("a3", "sanitize_filename() + save_stream()", "box", "#DBEAFE", "#2563EB", "size + SHA-256"),
                FlowStep("a4", "detect_file_type() + inspect_media_metadata()", "box", "#DBEAFE", "#2563EB", "MIME + FFprobe"),
                FlowStep("a5", "find_duplicate_by_hash()", "diamond", "#FEF3C7", "#D97706", "unique content"),
                FlowStep("a6", "promote_temporary_resource()", "external", "#F1F5F9", "#475569", "storage key"),
                FlowStep("a7", "persist_new_resource_bundle() + RESOURCE_INGESTION", "data", "#E0E7FF", "#4F46E5"),
            ],
        ),
        WorkflowSpec(
            stem="graph-3-b",
            title="Workflow 3-B — YouTube Registration Workflow",
            subtitle="URL validation, canonicalization, dedup, and immediate PENDING return",
            steps=[
                FlowStep("b1", "register_resource_url()", "box", "#DBEAFE", "#2563EB", "URLRegistrationRequest"),
                FlowStep("b2", "validate_learning_goal_access()", "diamond", "#FEF3C7", "#D97706", "owned goal"),
                FlowStep("b3", "parse_resource_url() + extract_youtube_video_id()", "box", "#DBEAFE", "#2563EB", "canonical URL"),
                FlowStep("b4", "find_duplicate_youtube_resource()", "diamond", "#FEF3C7", "#D97706", "new video_id"),
                FlowStep("b5", "persist_new_resource_bundle() + YOUTUBE_ACQUISITION", "external", "#F1F5F9", "#475569", "ResourceJob"),
                FlowStep("b6", "URLRegistrationResponse (PENDING)", "data", "#E0E7FF", "#4F46E5"),
            ],
        ),
        WorkflowSpec(
            stem="graph-3-c",
            title="Workflow 3-C — Video Acquisition Policy",
            subtitle="Authorization, duration, size, disk space, and strategy evaluation",
            steps=[
                FlowStep("c1", "fetch_video_metadata()", "box", "#DBEAFE", "#2563EB", "RemoteVideoMetadata"),
                FlowStep("c2", "evaluate_acquisition_authorization()", "diamond", "#FEF3C7", "#D97706", "auth check"),
                FlowStep("c3", "validate_video_duration() + validate_estimated_download_size()", "box", "#DBEAFE", "#2563EB", "limits check"),
                FlowStep("c4", "check_available_storage()", "diamond", "#FEF3C7", "#D97706", "disk ok"),
                FlowStep("c5", "select_video_processing_strategy()", "box", "#DCFCE7", "#16A34A", "strategy"),
                FlowStep("c6", "AcquisitionDecision", "data", "#E0E7FF", "#4F46E5"),
            ],
        ),
        WorkflowSpec(
            stem="graph-3-d",
            title="Workflow 3-D — Media & Transcript Acquisition",
            subtitle="Concurrent safe acquisition with independent partial failure resilience",
            steps=[
                FlowStep("d1", "execute_acquisition_job()", "box", "#DBEAFE", "#2563EB", "AcquisitionDecision"),
                FlowStep("d2", "_acquire_media_safely() || _acquire_transcript_safely()", "box", "#DCFCE7", "#16A34A", "results"),
                FlowStep("d3", "inspect_media_metadata() + calculate_content_hash()", "box", "#DBEAFE", "#2563EB", "VIDEO_MEDIA"),
                FlowStep("d4", "parse_subtitle_file() + normalize_transcript_segments()", "box", "#DBEAFE", "#2563EB", "TRANSCRIPT JSON"),
                FlowStep("d5", "determine_acquisition_status()", "diamond", "#FEF3C7", "#D97706", "COMPLETED/PARTIAL"),
                FlowStep("d6", "ResourceArtifact + MediaMetadata", "data", "#E0E7FF", "#4F46E5"),
            ],
        ),
        WorkflowSpec(
            stem="graph-3-e",
            title="Workflow 3-E — Background Worker Lifecycle",
            subtitle="PostgreSQL SKIP LOCKED claiming, lease expiry recovery, retries, cancel",
            steps=[
                FlowStep("e1", "recover_abandoned_jobs()", "box", "#DBEAFE", "#2563EB", "expired leases"),
                FlowStep("e2", "claim_pending_acquisition_job()", "external", "#F1F5F9", "#475569", "SKIP LOCKED"),
                FlowStep("e3", "execute_acquisition_job() (outside DB txn)", "box", "#DCFCE7", "#16A34A", "outcome"),
                FlowStep("e4", "release_job_lease()", "box", "#DBEAFE", "#2563EB", "COMPLETED/PENDING/FAILED"),
                FlowStep("e5", "Schedule RESOURCE_INGESTION (for Module 4)", "data", "#E0E7FF", "#4F46E5"),
            ],
        ),
        WorkflowSpec(
            stem="graph-3-f",
            title="Workflow 3-F — Unified ResourceManifest Generation",
            subtitle="Converging uploaded videos and acquired YouTube videos for Module 4",
            steps=[
                FlowStep("f1", "ResourceService.get_resource_manifest()", "box", "#DBEAFE", "#2563EB", "resource_id"),
                FlowStep("f2", "_require_owned_resource()", "diamond", "#FEF3C7", "#D97706", "authorized"),
                FlowStep("f3", "load ResourceVersion + MediaMetadata + Artifacts", "external", "#F1F5F9", "#475569", "rows"),
                FlowStep("f4", "assemble_resource_manifest()", "box", "#DCFCE7", "#16A34A", "manifest"),
                FlowStep("f5", "VideoProcessingInput (Module 4 Contract)", "data", "#E0E7FF", "#4F46E5"),
            ],
        ),
        WorkflowSpec(
            stem="graph-3-g",
            title="Workflow 3-G — Versioning, Refresh & Deletion",
            subtitle="Incremental updates, cooperative cancellation, and safe file cleanup",
            steps=[
                FlowStep("g1", "replace_file_version() / refresh_youtube_resource()", "box", "#DBEAFE", "#2563EB", "new bytes / refresh"),
                FlowStep("g2", "SHA-256 unchanged?", "diamond", "#FEF3C7", "#D97706", "changed"),
                FlowStep("g3", "Persist v(N+1) + RESOURCE_INGESTION job", "external", "#F1F5F9", "#475569", "version history"),
                FlowStep("g4", "delete_resource() -> soft_delete_resource()", "error", "#FEE2E2", "#DC2626", "deleted_at set"),
                FlowStep("g5", "cancel_resource_jobs() + delete stored artifacts", "box", "#DBEAFE", "#2563EB", "ResourceActionResponse"),
            ],
        ),
    ]


def _render_spec_dot(spec: WorkflowSpec) -> str:
    """
    Input:
        spec (WorkflowSpec):
            Workflow definition to serialize into Graphviz DOT syntax.

    Processing:
        1. Emit DOT node statements for each step with appropriate shapes.
        2. Emit directed edges with data-flow labels between consecutive steps.

    Output:
        str:
            Valid Graphviz DOT text.

    Edge Cases Considered:
        - Escapes quotes safely within labels.
    """
    shape_map = {
        "box": "box",
        "diamond": "diamond",
        "data": "parallelogram",
        "external": "cylinder",
        "error": "octagon",
    }
    lines = [
        f"digraph {spec.stem.replace('-', '_')} {{",
        "    rankdir=TB;",
        '    fontname="Segoe UI";',
        '    labelloc="t";',
        f'    label="{spec.title}";',
        '    node [fontname="Segoe UI", fontsize=10, penwidth=1.5];',
        '    edge [fontname="Segoe UI", fontsize=9, color="#475569"];',
    ]
    for step in spec.steps:
        g_shape = shape_map.get(step.shape, "box")
        lbl = step.label.replace('"', '\\"')
        lines.append(
            f'    {step.node_id} [label="{lbl}", shape={g_shape}, '
            f'style="filled", fillcolor="{step.fill}", color="{step.outline}"];'
        )
    for idx in range(len(spec.steps) - 1):
        cur = spec.steps[idx]
        nxt = spec.steps[idx + 1]
        lines.append(f'    {cur.node_id} -> {nxt.node_id} [label="{cur.edge_label}"];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def _render_spec_png(spec: WorkflowSpec, out_path: Path) -> None:
    """
    Input:
        spec (WorkflowSpec):
            Workflow specification to draw.
        out_path (Path):
            Destination PNG file path.

    Processing:
        1. Create a vertical Pillow canvas scaled to the number of workflow steps.
        2. Render title, subtitle, each node with distinct shape, and labeled arrows.
        3. Save image as PNG.

    Output:
        None: Writes PNG image to `out_path`.

    Edge Cases Considered:
        - Provides a deterministic local renderer when Graphviz `dot` is unavailable.
    """
    width = 1100
    height = 170 + len(spec.steps) * 125
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    title_font = _load_font(26, bold=True)
    sub_font = _load_font(15)
    node_font = _load_font(15)
    edge_font = _load_font(13)

    draw.text((width // 2, 42), spec.title, fill="#0F172A", font=title_font, anchor="mm")
    draw.text((width // 2, 74), spec.subtitle, fill="#475569", font=sub_font, anchor="mm")

    cx = width // 2
    y = 145
    for idx, step in enumerate(spec.steps):
        size = (680, 74) if step.shape == "diamond" else (640, 62)
        _draw_node(draw, (cx, y), size, step.shape, step.label, step.fill, step.outline, node_font)
        if idx < len(spec.steps) - 1:
            next_y = y + 120
            next_half = 37 if spec.steps[idx + 1].shape == "diamond" else 31
            cur_half = 37 if step.shape == "diamond" else 31
            _draw_arrow(draw, (cx, y + cur_half), (cx, next_y - next_half), step.edge_label, edge_font)
        y += 120

    image.save(out_path, format="PNG")


def _render_overview_png(specs: list[WorkflowSpec], out_path: Path) -> None:
    """
    Input:
        specs (list[WorkflowSpec]):
            All 7 Module 3 workflow specifications.
        out_path (Path):
            Destination path for combined overview `docs/graphs/graph-3.png`.

    Processing:
        1. Create a 2400x1320 summary grid showing all 7 workflows side-by-side.
        2. Render each workflow as a compact card with function flow labels.
        3. Save as PNG.

    Output:
        None: Writes overview diagram to `out_path`.

    Edge Cases Considered:
        - Keeps text concise so the combined overview remains readable at desktop resolution.
    """
    width, height = 2400, 1320
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    title_font = _load_font(34, bold=True)
    sub_font = _load_font(19)
    sec_font = _load_font(18, bold=True)
    body_font = _load_font(13)

    draw.text(
        (width // 2, 42),
        "HunarVerse AI — Module 3 Resource Management & Acquisition Overview",
        fill="#0F172A",
        font=title_font,
        anchor="mm",
    )
    draw.text(
        (width // 2, 78),
        "Detailed individual diagrams: graph-3-a.png through graph-3-g.png",
        fill="#475569",
        font=sub_font,
        anchor="mm",
    )

    cols = 4
    card_w, card_h = 540, 540
    gap_x, gap_y = 40, 40
    start_x, start_y = 60, 130

    for i, spec in enumerate(specs):
        row = i // cols
        col = i % cols
        x0 = start_x + col * (card_w + gap_x)
        y0 = start_y + row * (card_h + gap_y)
        draw.rounded_rectangle(
            [x0, y0, x0 + card_w, y0 + card_h],
            radius=16,
            fill="#F8FAFC",
            outline="#CBD5E1",
            width=3,
        )
        draw.text((x0 + card_w // 2, y0 + 30), spec.title, fill="#1E293B", font=sec_font, anchor="mm")
        ny = y0 + 82
        step_gap = (card_h - 115) // max(len(spec.steps), 1)
        for idx, step in enumerate(spec.steps):
            _draw_node(
                draw,
                (x0 + card_w // 2, ny),
                (470, 44),
                step.shape,
                step.label[:56],
                step.fill,
                step.outline,
                body_font,
            )
            if idx < len(spec.steps) - 1:
                _draw_arrow(
                    draw,
                    (x0 + card_w // 2, ny + 22),
                    (x0 + card_w // 2, ny + step_gap - 22),
                    "",
                    body_font,
                )
            ny += step_gap

    image.save(out_path, format="PNG")


def generate_all_module_3_graphs() -> list[Path]:
    """
    Input:
        None.

    Processing:
        1. Ensure `docs/graphs` exists.
        2. Write `.dot` and render `.png` for each of `graph-3-a` .. `graph-3-g`.
        3. Write combined `graph-3.dot` and render `graph-3.png`.

    Output:
        list[Path]:
            All generated DOT and PNG file paths.

    Edge Cases Considered:
        - Uses Graphviz `dot` when installed on PATH and falls back to Pillow locally.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    specs = _make_workflow_specs()
    dot_bin = shutil.which("dot")
    generated: list[Path] = []

    for spec in specs:
        dot_path = GRAPHS_DIR / f"{spec.stem}.dot"
        png_path = GRAPHS_DIR / f"{spec.stem}.png"
        dot_path.write_text(_render_spec_dot(spec), encoding="utf-8")
        if dot_bin:
            subprocess.run([dot_bin, "-Tpng", str(dot_path), "-o", str(png_path)], check=True)
        else:
            _render_spec_png(spec, png_path)
        generated.extend([dot_path, png_path])

    overview_dot = GRAPHS_DIR / "graph-3.dot"
    overview_png = GRAPHS_DIR / "graph-3.png"
    combined_dot = "\n\n".join(_render_spec_dot(spec) for spec in specs)
    overview_dot.write_text(combined_dot, encoding="utf-8")
    _render_overview_png(specs, overview_png)
    generated.extend([overview_dot, overview_png])
    return generated


if __name__ == "__main__":
    paths = generate_all_module_3_graphs()
    print(f"Generated {len(paths)} graph files under {GRAPHS_DIR}")
