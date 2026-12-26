"""Generate Module 1 execution workflow diagrams (graph-1.dot and graph-1.png)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GRAPHS_DIR = PROJECT_ROOT / "docs" / "graphs"
DOT_PATH = GRAPHS_DIR / "graph-1.dot"
PNG_PATH = GRAPHS_DIR / "graph-1.png"

DOT_SOURCE = """digraph HunarVerse_Module_1 {
    rankdir=TB;
    fontname="Segoe UI";
    fontsize=11;
    labelloc="t";
    label="HunarVerse AI — Module 1 Execution Workflow (Startup, Request Handling, Error Paths, Shutdown)";
    nodesep=0.55;
    ranksep=0.65;

    node [fontname="Segoe UI", fontsize=10, penwidth=1.5];
    edge [fontname="Segoe UI", fontsize=9, color="#475569"];

    subgraph cluster_startup {
        label="Application Startup & Lifespan";
        style="rounded,dashed";
        color="#94A3B8";
        fontcolor="#334155";

        env_vars [label="Environment / .env\\n(Future: Sarvam API, DBs)", shape=cylinder, style="filled,dashed", fillcolor="#F1F5F9", color="#64748B"];
        load_settings [label="load_settings()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        app_settings [label="AppSettings\\n(Typed Pydantic Model)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
        validate_cfg [label="validate_configuration()\\nCredentials & mode valid?", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        cfg_err [label="ConfigurationError\\n(Fail Fast Startup)", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];
        configure_log [label="configure_logging()\\n+ RequestContextFilter", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        select_provider [label="_resolve_effective_provider()\\nEffective == 'mock'?", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        init_providers [label="initialize_providers()\\nMock*Provider x7", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        provider_reg [label="ProviderRegistry\\n(Immutable Container)", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
        create_app [label="create_application()\\n+ application_lifespan()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];

        env_vars -> load_settings [label="env vars"];
        load_settings -> app_settings [label="AppSettings"];
        app_settings -> validate_cfg [label="AppSettings"];
        validate_cfg -> cfg_err [label="invalid / missing key"];
        validate_cfg -> configure_log [label="validated AppSettings"];
        configure_log -> select_provider [label="settings.ai_provider"];
        select_provider -> cfg_err [label="unsupported / unimplemented"];
        select_provider -> init_providers [label="'mock'"];
        init_providers -> provider_reg [label="ProviderRegistry"];
        provider_reg -> create_app [label="app.state.providers"];
    }

    subgraph cluster_runtime {
        label="HTTP Request Lifecycle & Error Handling";
        style="rounded,dashed";
        color="#94A3B8";
        fontcolor="#334155";

        incoming [label="HTTP Request\\nGET / | /health | /health/ready", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];
        req_mw [label="request_id_middleware()\\ngenerate_request_id()", shape=box, style="rounded,filled", fillcolor="#DBEAFE", color="#2563EB"];
        route_dispatch [label="Route Handler\\nget_root_info() | get_health_status() | check_readiness()", shape=box, style="rounded,filled", fillcolor="#DCFCE7", color="#16A34A"];
        exc_check [label="Exception Raised?", shape=diamond, style="filled", fillcolor="#FEF3C7", color="#D97706"];
        app_exc [label="handle_application_exception()\\nbuild_error_response()", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];
        unexp_exc [label="handle_unexpected_exception()\\nSafe 500 (No Traceback)", shape=octagon, style="filled", fillcolor="#FEE2E2", color="#DC2626"];
        http_resp [label="JSONResponse / Schema\\n+ X-Request-ID Header", shape=parallelogram, style="filled", fillcolor="#E0E7FF", color="#4F46E5"];

        incoming -> req_mw [label="Request"];
        req_mw -> route_dispatch [label="request.state.request_id"];
        route_dispatch -> exc_check [label="result / error"];
        exc_check -> http_resp [label="no error"];
        exc_check -> app_exc [label="HunarVerseError"];
        exc_check -> unexp_exc [label="Exception"];
        app_exc -> http_resp [label="ErrorResponse"];
        unexp_exc -> http_resp [label="ErrorResponse (500)"];
    }

    shutdown [label="application_lifespan() exit\\nLog Safe Shutdown", shape=box, style="rounded,filled", fillcolor="#F1F5F9", color="#475569"];

    create_app -> incoming [label="FastAPI app"];
    http_resp -> shutdown [label="SIGTERM / exit", style=dashed];
}
"""


def write_dot_file() -> Path:
    """
    Input:
        None.

    Processing:
        1. Ensure `docs/graphs` directory exists.
        2. Write `DOT_SOURCE` to `docs/graphs/graph-1.dot` using UTF-8 encoding.
        3. Return the path to the written DOT file.

    Output:
        Path:
            Filesystem path of `docs/graphs/graph-1.dot`.

    Edge Cases Considered:
        - Creates parent directories automatically if missing.
    """
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")
    return DOT_PATH


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """
    Input:
        size (int):
            Desired font point size.
        bold (bool):
            Whether to prefer a bold system font variant.

    Processing:
        1. Attempt to load Windows Segoe UI or Arial TrueType fonts.
        2. Fall back to Pillow's built-in default font if no TrueType font is found.

    Output:
        ImageFont.FreeTypeFont | ImageFont.ImageFont:
            Usable Pillow font object.

    Edge Cases Considered:
        - Never crashes if system fonts are missing in minimal environments.
    """
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_node(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    size: tuple[int, int],
    shape: str,
    text: str,
    fill: str,
    outline: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> None:
    """
    Input:
        draw (ImageDraw.ImageDraw):
            Active Pillow drawing context.
        center (tuple[int, int]):
            Pixel (x, y) center coordinate of the node.
        size (tuple[int, int]):
            Pixel (width, height) bounding size of the node.
        shape (str):
            One of 'box', 'diamond', 'data', 'error', or 'external'.
        text (str):
            Multi-line label centered inside the node.
        fill (str):
            Hex fill color string.
        outline (str):
            Hex border color string.
        font (ImageFont.FreeTypeFont | ImageFont.ImageFont):
            Font used to render the node label.

    Processing:
        1. Compute bounding coordinates from center and size.
        2. Render the requested geometric shape.
        3. Draw centered multi-line text inside the shape.

    Output:
        None: Draws directly onto the Pillow ImageDraw canvas.

    Edge Cases Considered:
        - Supports all five required node categories distinctly.
    """
    cx, cy = center
    w, h = size
    x0, y0, x1, y1 = cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2

    if shape == "box":
        draw.rounded_rectangle([x0, y0, x1, y1], radius=14, fill=fill, outline=outline, width=3)
    elif shape == "diamond":
        points = [(cx, y0), (x1, cy), (cx, y1), (x0, cy)]
        draw.polygon(points, fill=fill, outline=outline)
        draw.line(points + [points[0]], fill=outline, width=3)
    elif shape == "data":
        slant = 20
        points = [(x0 + slant, y0), (x1, y0), (x1 - slant, y1), (x0, y1)]
        draw.polygon(points, fill=fill, outline=outline)
        draw.line(points + [points[0]], fill=outline, width=3)
    elif shape == "error":
        cut = 16
        points = [
            (x0 + cut, y0),
            (x1 - cut, y0),
            (x1, y0 + cut),
            (x1, y1 - cut),
            (x1 - cut, y1),
            (x0 + cut, y1),
            (x0, y1 - cut),
            (x0, y0 + cut),
        ]
        draw.polygon(points, fill=fill, outline=outline)
        draw.line(points + [points[0]], fill=outline, width=3)
    elif shape == "external":
        draw.rectangle([x0, y0 + 10, x1, y1 - 10], fill=fill, outline=outline, width=2)
        draw.ellipse([x0, y0, x1, y0 + 20], fill=fill, outline=outline, width=2)
        draw.ellipse([x0, y1 - 20, x1, y1], fill=fill, outline=outline, width=2)

    draw.multiline_text((cx, cy), text, fill="#0F172A", font=font, anchor="mm", align="center")


def _draw_arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    label: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    color: str = "#475569",
    label_offset: tuple[int, int] = (0, 0),
) -> None:
    """
    Input:
        draw (ImageDraw.ImageDraw):
            Active Pillow drawing context.
        start (tuple[int, int]):
            Starting (x, y) pixel point of the arrow shaft.
        end (tuple[int, int]):
            Ending (x, y) pixel point (arrowhead tip).
        label (str):
            Data-flow text rendered near the midpoint of the arrow.
        font (ImageFont.FreeTypeFont | ImageFont.ImageFont):
            Font used to render the arrow label.
        color (str):
            Hex color for the arrow line and head.
        label_offset (tuple[int, int]):
            Optional (dx, dy) pixel offset for label readability.

    Processing:
        1. Draw the shaft line from `start` to `end`.
        2. Compute and fill a triangular arrowhead pointing toward `end`.
        3. Draw a subtle white pill behind `label` and render the label text.

    Output:
        None: Draws directly onto the Pillow ImageDraw canvas.

    Edge Cases Considered:
        - Handles vertical, horizontal, and diagonal arrows using vector normalization.
    """
    sx, sy = start
    ex, ey = end
    draw.line([start, end], fill=color, width=3)

    dx, dy = ex - sx, ey - sy
    length = max((dx * dx + dy * dy) ** 0.5, 1.0)
    ux, uy = dx / length, dy / length
    px, py = -uy, ux

    head_len = 13
    head_w = 7
    p1 = (ex - ux * head_len + px * head_w, ey - uy * head_len + py * head_w)
    p2 = (ex - ux * head_len - px * head_w, ey - uy * head_len - py * head_w)
    draw.polygon([end, p1, p2], fill=color)

    if label:
        mx = (sx + ex) // 2 + label_offset[0]
        my = (sy + ey) // 2 + label_offset[1]
        bbox = draw.textbbox((mx, my), label, font=font, anchor="mm")
        pad = 4
        draw.rectangle(
            [bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad],
            fill="#FFFFFF",
        )
        draw.text((mx, my), label, fill="#334155", font=font, anchor="mm")


def render_png_with_pillow(output_path: Path) -> Path:
    """
    Input:
        output_path (Path):
            Destination filesystem path for the rendered PNG diagram.

    Processing:
        1. Create a high-resolution white canvas (2200x1650).
        2. Draw section frames for Startup, Runtime Request Handling, and Legend.
        3. Draw all actual Module 1 function, decision, data, external, and error nodes.
        4. Connect nodes with labeled data-flow arrows matching `graph-1.dot`.
        5. Save the PNG image to `output_path`.

    Output:
        Path:
            Filesystem path of the generated PNG image.

    Edge Cases Considered:
        - Provides a deterministic local fallback when Graphviz `dot` is not installed.
    """
    width, height = 2200, 1650
    image = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    title_font = _load_font(34, bold=True)
    subtitle_font = _load_font(20, bold=False)
    section_font = _load_font(22, bold=True)
    node_font = _load_font(17, bold=False)
    label_font = _load_font(15, bold=False)

    draw.text(
        (width // 2, 48),
        "HunarVerse AI — Module 1 Execution Workflow",
        fill="#0F172A",
        font=title_font,
        anchor="mm",
    )
    draw.text(
        (width // 2, 86),
        "Configuration, Logging, Provider Selection, FastAPI Request Handling, Error Paths & Shutdown",
        fill="#475569",
        font=subtitle_font,
        anchor="mm",
    )

    # Section boxes
    draw.rounded_rectangle(
        [60, 130, 1080, 1450], radius=18, fill="#F8FAFC", outline="#CBD5E1", width=3
    )
    draw.text(
        (570, 165),
        "1. Application Startup & Lifespan",
        fill="#1E293B",
        font=section_font,
        anchor="mm",
    )

    draw.rounded_rectangle(
        [1130, 130, 2140, 1450], radius=18, fill="#F8FAFC", outline="#CBD5E1", width=3
    )
    draw.text(
        (1635, 165),
        "2. HTTP Request Handling & Shutdown",
        fill="#1E293B",
        font=section_font,
        anchor="mm",
    )

    # Startup nodes
    _draw_node(
        draw,
        (460, 255),
        (350, 82),
        "external",
        "Environment / .env\n(Future: Sarvam API, DBs)",
        "#F1F5F9",
        "#64748B",
        node_font,
    )
    _draw_node(
        draw,
        (460, 395),
        (320, 74),
        "box",
        "load_settings()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (460, 525),
        (340, 74),
        "data",
        "AppSettings\n(Typed Pydantic Model)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_node(
        draw,
        (460, 685),
        (390, 120),
        "diamond",
        "validate_configuration()\nMode & credentials valid?",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (885, 685),
        (290, 92),
        "error",
        "ConfigurationError\n(Fail Fast Startup)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (460, 865),
        (360, 76),
        "box",
        "configure_logging()\n+ RequestContextFilter",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (460, 1020),
        (420, 118),
        "diamond",
        "_resolve_effective_provider()\nEffective == 'mock'?",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (885, 1020),
        (290, 92),
        "error",
        "ConfigurationError\n(No Silent Fallback)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (460, 1185),
        (360, 76),
        "box",
        "initialize_providers()\nMock*Provider x7",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (460, 1320),
        (350, 76),
        "data",
        "ProviderRegistry\n(Immutable Container)",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )

    # Startup arrows
    _draw_arrow(draw, (460, 296), (460, 358), "env vars", label_font)
    _draw_arrow(draw, (460, 432), (460, 488), "raw config", label_font)
    _draw_arrow(draw, (460, 562), (460, 625), "AppSettings", label_font)
    _draw_arrow(draw, (655, 685), (740, 685), "invalid", label_font, color="#DC2626")
    _draw_arrow(draw, (460, 745), (460, 827), "validated AppSettings", label_font)
    _draw_arrow(draw, (460, 903), (460, 961), "settings.ai_provider", label_font)
    _draw_arrow(draw, (670, 1020), (740, 1020), "other", label_font, color="#DC2626")
    _draw_arrow(draw, (460, 1079), (460, 1147), "'mock'", label_font)
    _draw_arrow(draw, (460, 1223), (460, 1282), "ProviderRegistry", label_font)

    # Runtime nodes
    _draw_node(
        draw,
        (1470, 255),
        (410, 78),
        "box",
        "create_application()\n+ application_lifespan()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (1470, 395),
        (420, 78),
        "data",
        "HTTP Request\nGET / | /health | /health/ready",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_node(
        draw,
        (1470, 540),
        (390, 78),
        "box",
        "request_id_middleware()\ngenerate_request_id()",
        "#DBEAFE",
        "#2563EB",
        node_font,
    )
    _draw_node(
        draw,
        (1470, 690),
        (470, 82),
        "box",
        "Route Handlers\nget_root_info() | get_health_status()\ncheck_readiness()",
        "#DCFCE7",
        "#16A34A",
        node_font,
    )
    _draw_node(
        draw,
        (1470, 865),
        (340, 116),
        "diamond",
        "Exception Raised?",
        "#FEF3C7",
        "#D97706",
        node_font,
    )
    _draw_node(
        draw,
        (1930, 820),
        (315, 86),
        "error",
        "handle_application_exception()\nbuild_error_response()",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (1930, 950),
        (315, 86),
        "error",
        "handle_unexpected_exception()\nSafe 500 (No Traceback)",
        "#FEE2E2",
        "#DC2626",
        node_font,
    )
    _draw_node(
        draw,
        (1470, 1085),
        (420, 82),
        "data",
        "JSONResponse / ErrorResponse\n+ X-Request-ID Header",
        "#E0E7FF",
        "#4F46E5",
        node_font,
    )
    _draw_node(
        draw,
        (1470, 1295),
        (390, 82),
        "box",
        "application_lifespan() exit\nLog Safe Shutdown",
        "#F1F5F9",
        "#475569",
        node_font,
    )

    # Cross-section arrow from ProviderRegistry to create_application
    draw.line([(635, 1320), (1105, 1320), (1105, 255), (1265, 255)], fill="#2563EB", width=3)
    _draw_arrow(
        draw,
        (1200, 255),
        (1265, 255),
        "app.state.providers",
        label_font,
        color="#2563EB",
        label_offset=(-95, -24),
    )

    # Runtime arrows
    _draw_arrow(draw, (1470, 294), (1470, 356), "FastAPI app", label_font)
    _draw_arrow(draw, (1470, 434), (1470, 501), "Request", label_font)
    _draw_arrow(draw, (1470, 579), (1470, 649), "request.state.request_id", label_font)
    _draw_arrow(draw, (1470, 731), (1470, 807), "result / exception", label_font)
    _draw_arrow(draw, (1470, 923), (1470, 1044), "no error", label_font)
    _draw_arrow(
        draw,
        (1640, 855),
        (1772, 825),
        "HunarVerseError",
        label_font,
        color="#DC2626",
        label_offset=(0, -18),
    )
    _draw_arrow(
        draw,
        (1640, 880),
        (1772, 945),
        "Exception",
        label_font,
        color="#DC2626",
        label_offset=(-10, 18),
    )
    _draw_arrow(
        draw,
        (1930, 993),
        (1680, 1085),
        "ErrorResponse",
        label_font,
        color="#DC2626",
        label_offset=(24, 18),
    )
    draw.line([(1772, 863), (1735, 863), (1735, 1065), (1680, 1065)], fill="#DC2626", width=2)
    _draw_arrow(draw, (1470, 1126), (1470, 1254), "SIGTERM / exit", label_font)

    # Legend bar
    draw.rounded_rectangle(
        [60, 1490, 2140, 1600], radius=14, fill="#FFFFFF", outline="#CBD5E1", width=2
    )
    legend_y = 1545
    draw.text((135, legend_y), "Legend:", fill="#0F172A", font=section_font, anchor="mm")
    _draw_node(
        draw, (380, legend_y), (180, 52), "box", "Function", "#DBEAFE", "#2563EB", label_font
    )
    _draw_node(
        draw, (680, legend_y), (180, 62), "diamond", "Decision", "#FEF3C7", "#D97706", label_font
    )
    _draw_node(
        draw,
        (1010, legend_y),
        (210, 52),
        "data",
        "Data Structure",
        "#E0E7FF",
        "#4F46E5",
        label_font,
    )
    _draw_node(
        draw, (1370, legend_y), (210, 52), "error", "Error Path", "#FEE2E2", "#DC2626", label_font
    )
    _draw_node(
        draw,
        (1760, legend_y),
        (260, 62),
        "external",
        "External / Future",
        "#F1F5F9",
        "#64748B",
        label_font,
    )

    image.save(output_path, format="PNG")
    return output_path


def generate_graph_outputs() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write `docs/graphs/graph-1.dot` using `write_dot_file()`.
        2. Check if Graphviz `dot` executable is available on PATH.
        3. Render `docs/graphs/graph-1.png` using `dot` if available; otherwise
           use deterministic local `render_png_with_pillow()`.
        4. Return both generated paths.

    Output:
        tuple[Path, Path]:
            Tuple containing `(dot_path, png_path)`.

    Edge Cases Considered:
        - Falls back cleanly to Pillow when Graphviz `dot` is not installed on Windows.
    """
    dot_path = write_dot_file()
    dot_bin = shutil.which("dot")
    if dot_bin:
        subprocess.run(
            [dot_bin, "-Tpng", str(dot_path), "-o", str(PNG_PATH)],
            check=True,
        )
    else:
        render_png_with_pillow(PNG_PATH)
    return dot_path, PNG_PATH


if __name__ == "__main__":
    dot_file, png_file = generate_graph_outputs()
    print(f"Generated DOT: {dot_file}")
    print(f"Generated PNG: {png_file}")
