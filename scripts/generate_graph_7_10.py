"""Generate function-level Graphviz diagram for Module 7.10 Visual Teaching."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-7.10.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-7.10.png"

DOT_SOURCE = """digraph Module_7_10_Visual_Teaching {
    rankdir=TB;
    node [shape=box, style="rounded,filled", fillcolor="#1e293b", fontcolor="#f8fafc",
          color="#38bdf8", fontname="Segoe UI"];
    edge [color="#94a3b8", fontcolor="#cbd5e1", fontname="Segoe UI", fontsize=9];

    step [label="VisualTeachingService.register_lesson_steps()\\n(TeachingStepSpec)"];
    ground [label="VisualGroundingEngine.ground_from_ocr_regions()\\n(GroundingResult)"];
    plan [label="AnnotationPlanner.plan_instruction_annotation()\\n(AnnotationSpecification)"];
    coord [label="map_capture_to_overlay_box() / map_video_to_viewport_box()"];
    render [label="Electron Click-Through Overlay / camera-annotations.js"];
    track [label="TemplateAnnotationTracker.update()\\n(TRACKING / TARGET_LOST / REACQUIRED)"];
    verify [label="ClosedLoopActionVerifier.verify_step()\\n(ActionLifecycle vs VerificationStatus)"];
    prog [label="AutomaticProgressionController.decide()\\n(Idempotent Next / Correct / Wait)"];
    sync [label="MultimodalResponseBuilder.build_response()\\n(Voice + Activation/Removal Events)"];

    step -> ground -> plan -> coord -> render;
    render -> track;
    track -> render [label="Geometry or Hide"];
    render -> verify [label="Learner Action"];
    verify -> prog;
    prog -> sync [label="CORRECT / VALID_ALT -> Remove + Next"];
    prog -> plan [label="INCORRECT -> Corrective Annotation"];
    sync -> render;
}
"""


def generate_graph_7_10() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write Module 7.10 DOT source to `docs/graphs/graph-7.10.dot`.
        2. Render clean high-contrast PNG architecture flow diagram via Pillow.

    Output:
        tuple[Path, Path]:
            Generated `(dot_path, png_path)` tuple.

    Edge Cases Considered:
        - Creates parent directories automatically if missing.
    """
    DOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")

    steps = [
        ("1. Lesson & Step Context", "VisualTeachingService.register_lesson_steps() -> TeachingStepSpec"),
        ("2. Visual Grounding", "VisualGroundingEngine.ground_from_ocr_regions() -> GroundingResult"),
        ("3. Annotation Planning", "AnnotationPlanner -> AnnotationSpecification (accessible badges)"),
        ("4. Coordinate Mapping", "map_capture_to_overlay_box() / map_video_to_viewport_box()"),
        ("5. Click-Through & Camera Render", "Electron transparent overlay + camera-annotations.js SVG"),
        ("6. Dynamic Target Tracking", "TemplateAnnotationTracker.update() (TRACKING / TARGET_LOST)"),
        ("7. Action Verification", "ClosedLoopActionVerifier.verify_step() (CORRECT / INCORRECT / ALT)"),
        ("8. Idempotent Progression + Sync", "AutomaticProgressionController + MultimodalResponseBuilder"),
    ]
    w, h = 1100, 990
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    draw.text(
        (34, 24),
        "HunarVerse AI — Module 7.10 Closed-Loop Visual Teaching & Annotation Flow",
        fill=(56, 189, 248),
        font=font,
    )

    y = 70
    for idx, (title, sub) in enumerate(steps):
        draw.rounded_rectangle((60, y, w - 60, y + 78), radius=12, fill=(30, 41, 59), outline=(56, 189, 248), width=2)
        draw.text((84, y + 16), title, fill=(248, 250, 252), font=font)
        draw.text((84, y + 44), sub, fill=(203, 213, 225), font=font)
        if idx < len(steps) - 1:
            mx = w // 2
            draw.line((mx, y + 78, mx, y + 104), fill=(148, 163, 184), width=3)
            draw.polygon([(mx - 7, y + 98), (mx + 7, y + 98), (mx, y + 108)], fill=(56, 189, 248))
        y += 108

    img.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    dp, pp = generate_graph_7_10()
    print(f"Generated: {dp.name}, {pp.name}")
