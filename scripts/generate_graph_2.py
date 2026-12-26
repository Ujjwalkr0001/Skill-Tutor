"""Generate Module 2 execution workflow diagrams (graph-2.dot and graph-2.png)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
from scripts.generate_graphs import _draw_arrow, _draw_node, _load_font

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-2.dot"
PNG_PATH = GRAPHS_DIR / "graph-2.png"

DOT_SOURCE = """digraph HunarVerse_Module_2 {
    rankdir=TB;
    fontname="Segoe UI";
    fontsize=11;
    labelloc="t";
    label="HunarVerse AI — Module 2 Execution Workflows (A: Registration, B: Preferences, C: Goals, D: Context)";
    node [fontname="Segoe UI", fontsize=10, penwidth=1.5];
    edge [fontname="Segoe UI", fontsize=9, color="#475569"];

    subgraph cluster_a {
        label="Workflow A — Learner Registration";
        a_reg [label="register_learner()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        a_val [label="validate_learner_registration()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        a_svc [label="service.create_learner()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        a_prefs [label="initialize_default_preferences()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        a_cons [label="initialize_consent_preferences()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        a_db [label="repo.persist_learner_bundle()", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
        a_resp [label="LearnerRegistrationResponse", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
        a_err [label="ValidationError / ConflictError", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];

        a_reg -> a_val [label="LearnerCreateRequest"];
        a_val -> a_err [label="invalid"];
        a_val -> a_svc [label="validated"];
        a_svc -> a_prefs [label="learner_id"];
        a_prefs -> a_cons [label="LearnerPreferences"];
        a_cons -> a_db [label="TX: atomic insert"];
        a_db -> a_resp [label="build_learner_response()"];
    }

    subgraph cluster_b {
        label="Workflow B — Preference Update";
        b_ep [label="update_preferences_endpoint()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        b_auth [label="get_current_learner()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        b_lang [label="validate_language_preferences()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        b_time [label="validate_learning_availability()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        b_db [label="repo.persist_preferences()", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
        b_resp [label="PreferenceResponse", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
        b_err [label="UnauthorizedError / ValidationError", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];

        b_ep -> b_auth [label="Bearer JWT"];
        b_auth -> b_err [label="401"];
        b_auth -> b_lang [label="Learner"];
        b_lang -> b_time [label="normalized langs"];
        b_time -> b_db [label="updated entity"];
        b_db -> b_resp [label="build_preference_response()"];
    }

    subgraph cluster_c {
        label="Workflow C — Learning Goal Creation";
        c_ep [label="create_goal_endpoint()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        c_auth [label="get_current_learner()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        c_val [label="validate_learning_goal()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        c_svc [label="service.create_learning_goal()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        c_db [label="repo.persist_learning_goal()", shape=cylinder, style="filled", fillcolor="#F1F5F9", color="#475569"];
        c_resp [label="LearningGoalResponse", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];

        c_ep -> c_auth [label="Bearer JWT"];
        c_auth -> c_val [label="LearningGoalCreateRequest"];
        c_val -> c_svc [label="validated goal"];
        c_svc -> c_db [label="LearningGoal"];
        c_db -> c_resp [label="HTTP 201"];
    }

    subgraph cluster_d {
        label="Workflow D — Learner Context Generation";
        d_ctx [label="get_learner_context()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
        d_prof [label="load_learner_profile()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        d_goal [label="load_active_learning_goal()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        d_own [label="validate_resource_ownership()", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        d_wk [label="calculate_weekly_learning_time()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        d_asm [label="assemble_learner_context()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
        d_out [label="LearnerContext (Read Model)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
        d_err [label="ForbiddenError / ConflictError", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];

        d_ctx -> d_prof [label="learner_id"];
        d_ctx -> d_goal [label="goal_id"];
        d_prof -> d_wk [label="LearnerPreferences"];
        d_goal -> d_own [label="LearningGoal"];
        d_own -> d_err [label="403 / 409"];
        d_own -> d_asm [label="owned active goal"];
        d_wk -> d_asm [label="weekly_minutes"];
        d_asm -> d_out [label="is_mastery_verified=False"];
    }
}
"""


def write_dot_file() -> Path:
    """
    Input:
        None.

    Processing:
        1. Ensure `docs/graphs` exists.
        2. Write `DOT_SOURCE` to `docs/graphs/graph-2.dot`.

    Output:
        Path:
            Filesystem path of `docs/graphs/graph-2.dot`.

    Edge Cases Considered:
        - Creates parent directories automatically if missing.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")
    return DOT_PATH


def render_png_with_pillow(output_path: Path) -> Path:
    """
    Input:
        output_path (Path):
            Destination filesystem path for `graph-2.png`.

    Processing:
        1. Create a 2400x1680 canvas divided into four workflow quadrants (A, B, C, D).
        2. Draw distinct node shapes matching `graph-2.dot` with labeled data-flow arrows.
        3. Draw a shared legend bar and save the PNG file.

    Output:
        Path:
            Filesystem path of the rendered PNG image.

    Edge Cases Considered:
        - Deterministic local fallback when Graphviz `dot` executable is absent on Windows.
    """
    width, height = 2400, 1680
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    title_font = _load_font(34, bold=True)
    subtitle_font = _load_font(19)
    section_font = _load_font(21, bold=True)
    node_font = _load_font(15)
    label_font = _load_font(13)

    draw.text(
        (width // 2, 42),
        "HunarVerse AI — Module 2 Execution Workflows",
        fill="#0F172A",
        font=title_font,
        anchor="mm",
    )
    draw.text(
        (width // 2, 78),
        "A: Registration  |  B: Preference Update  |  C: Goal Creation  |  D: Learner Context Builder",
        fill="#475569",
        font=subtitle_font,
        anchor="mm",
    )

    quads = [
        (50, 110, 1175, 795, "Workflow A — Learner Registration"),
        (1225, 110, 2350, 795, "Workflow B — Preference Update"),
        (50, 825, 1175, 1510, "Workflow C — Learning Goal Creation"),
        (1225, 825, 2350, 1510, "Workflow D — Learner Context Generation"),
    ]
    for x0, y0, x1, y1, title in quads:
        draw.rounded_rectangle(
            [x0, y0, x1, y1], radius=16, fill="#F8FAFC", outline="#CBD5E1", width=3
        )
        draw.text(((x0 + x1) // 2, y0 + 30), title, fill="#1E293B", font=section_font, anchor="mm")

    # Workflow A
    _draw_node(
        draw, (460, 200), (310, 56), "box", "register_learner()", "#DBEAFE", "#2563EB", node_font
    )
    _draw_node(
        draw,
        (460, 300),
        (360, 76),
        "diamond",
        "validate_learner_registration()",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (930, 300),
        (300, 66),
        "error",
        "ValidationError / ConflictError\n(422 / 409)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (460, 415),
        (340, 56),
        "box",
        "service.create_learner()\n+ Argon2id hash_password()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (460, 515),
        (420, 56),
        "box",
        "initialize_default_preferences()\n+ initialize_consent_preferences()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (460, 615),
        (350, 64),
        "external",
        "repo.persist_learner_bundle()\n(Atomic TX + Rollback)",
        "#F1F5F9",
        "#475569",
        node_font,
    )
    _draw_node(
        draw,
        (460, 720),
        (370, 58),
        "data",
        "LearnerRegistrationResponse\n(HTTP 201 + JWT)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_arrow(draw, (460, 228), (460, 262), "LearnerCreateRequest", label_font)
    _draw_arrow(draw, (640, 300), (780, 300), "invalid", label_font, color="#DC2626")
    _draw_arrow(draw, (460, 338), (460, 387), "validated data", label_font)
    _draw_arrow(draw, (460, 443), (460, 487), "Learner ORM", label_font)
    _draw_arrow(draw, (460, 543), (460, 583), "prefs + consent", label_font)
    _draw_arrow(draw, (460, 647), (460, 691), "build_learner_response()", label_font)

    # Workflow B
    _draw_node(
        draw,
        (1640, 200),
        (350, 56),
        "box",
        "update_preferences_endpoint()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1640, 300),
        (330, 76),
        "diamond",
        "get_current_learner()\nValid Bearer JWT?",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (2105, 300),
        (290, 66),
        "error",
        "UnauthorizedError\n(401)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (1640, 415),
        (390, 56),
        "box",
        "validate_language_preferences()\n+ normalize_language_code()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1640, 515),
        (390, 56),
        "box",
        "validate_learning_availability()\n+ calculate_weekly_learning_time()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1640, 615),
        (350, 64),
        "external",
        "repo.persist_preferences()\n(PostgreSQL)",
        "#F1F5F9",
        "#475569",
        node_font,
    )
    _draw_node(
        draw,
        (1640, 720),
        (360, 58),
        "data",
        "PreferenceResponse\n(weekly_available_minutes)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_arrow(draw, (1640, 228), (1640, 262), "PreferenceUpdateRequest", label_font)
    _draw_arrow(draw, (1805, 300), (1960, 300), "401", label_font, color="#DC2626")
    _draw_arrow(draw, (1640, 338), (1640, 387), "Learner", label_font)
    _draw_arrow(draw, (1640, 443), (1640, 487), "normalized langs", label_font)
    _draw_arrow(draw, (1640, 543), (1640, 583), "merged prefs", label_font)
    _draw_arrow(draw, (1640, 647), (1640, 691), "build_preference_response()", label_font)

    # Workflow C
    _draw_node(
        draw, (590, 920), (320, 56), "box", "create_goal_endpoint()", "#DBEAFE", "#2563EB", node_font
    )
    _draw_node(
        draw,
        (590, 1025),
        (330, 74),
        "diamond",
        "get_current_learner()",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (590, 1135),
        (370, 56),
        "box",
        "validate_learning_goal()\n(Arbitrary skill allowed)",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (590, 1235),
        (350, 56),
        "box",
        "service.create_learning_goal()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (590, 1335),
        (350, 64),
        "external",
        "repo.persist_learning_goal()\n(PostgreSQL)",
        "#F1F5F9",
        "#475569",
        node_font,
    )
    _draw_node(
        draw,
        (590, 1435),
        (350, 58),
        "data",
        "LearningGoalResponse\n(HTTP 201)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_arrow(draw, (590, 948), (590, 988), "Bearer JWT", label_font)
    _draw_arrow(draw, (590, 1062), (590, 1107), "LearningGoalCreateRequest", label_font)
    _draw_arrow(draw, (590, 1163), (590, 1207), "cleaned fields", label_font)
    _draw_arrow(draw, (590, 1263), (590, 1303), "LearningGoal ORM", label_font)
    _draw_arrow(draw, (590, 1367), (590, 1406), "persisted goal", label_font)

    # Workflow D
    _draw_node(
        draw,
        (1710, 915),
        (320, 56),
        "box",
        "get_learner_context()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (1490, 1020),
        (320, 56),
        "box",
        "load_learner_profile()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1910, 1020),
        (340, 56),
        "box",
        "load_active_learning_goal()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1490, 1135),
        (340, 56),
        "box",
        "calculate_weekly_learning_time()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1910, 1135),
        (340, 74),
        "diamond",
        "validate_resource_ownership()\n+ status != ARCHIVED",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (2205, 1135),
        (230, 68),
        "error",
        "Forbidden (403)\nConflict (409)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (1710, 1275),
        (380, 60),
        "box",
        "assemble_learner_context()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (1710, 1410),
        (420, 66),
        "data",
        "LearnerContext (Read Model)\nis_mastery_verified = False",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_arrow(draw, (1640, 943), (1510, 992), "learner_id", label_font)
    _draw_arrow(draw, (1780, 943), (1890, 992), "goal_id", label_font)
    _draw_arrow(draw, (1490, 1048), (1490, 1107), "preferences", label_font)
    _draw_arrow(draw, (1910, 1048), (1910, 1098), "LearningGoal", label_font)
    _draw_arrow(draw, (2080, 1135), (2090, 1135), "", label_font, color="#DC2626")
    _draw_arrow(draw, (1490, 1163), (1650, 1245), "weekly_minutes", label_font)
    _draw_arrow(draw, (1910, 1172), (1770, 1245), "owned goal", label_font)
    _draw_arrow(draw, (1710, 1305), (1710, 1377), "LearnerContext", label_font)

    # Legend
    draw.rounded_rectangle(
        [50, 1545, 2350, 1645], radius=14, fill="#FFFFFF", outline="#CBD5E1", width=2
    )
    ly = 1595
    draw.text((130, ly), "Legend:", fill="#0F172A", font=section_font, anchor="mm")
    _draw_node(draw, (410, ly), (180, 48), "box", "Function", "#DBEAFE", "#2563EB", label_font)
    _draw_node(draw, (740, ly), (180, 58), "diamond", "Decision", "#FEF3C7", "#D97706", label_font)
    _draw_node(draw, (1100, ly), (220, 48), "data", "Schema / Output", "#E0E7FF", "#4F46E5", label_font)
    _draw_node(draw, (1480, ly), (210, 48), "error", "Error Path", "#FEE2E2", "#DC2626", label_font)
    _draw_node(draw, (1910, ly), (260, 58), "external", "Database / TX", "#F1F5F9", "#475569", label_font)

    image.save(output_path, format="PNG")
    return output_path


def generate_graph_outputs() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-2.dot` using `write_dot_file()`.
        2. Render `docs/graphs/graph-2.png` with Graphviz `dot` if installed,
           otherwise use local Pillow renderer.

    Output:
        tuple[Path, Path]:
            Tuple `(dot_path, png_path)`.

    Edge Cases Considered:
        - Falls back gracefully when Graphviz `dot` is absent.
    """
    dot_path = write_dot_file()
    dot_bin = shutil.which("dot")
    if dot_bin:
        subprocess.run([dot_bin, "-Tpng", str(dot_path), "-o", str(PNG_PATH)], check=True)
    else:
        render_png_with_pillow(PNG_PATH)
    return dot_path, PNG_PATH


if __name__ == "__main__":
    dot_file, png_file = generate_graph_outputs()
    print(f"Generated DOT: {dot_file}")
    print(f"Generated PNG: {png_file}")
