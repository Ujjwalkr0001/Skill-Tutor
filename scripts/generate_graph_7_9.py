"""Generate function-level Graphviz diagram for Module 7.9 Adaptive Perception."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DOT_PATH = ROOT / "docs" / "graphs" / "graph-7.9.dot"
PNG_PATH = ROOT / "docs" / "graphs" / "graph-7.9.png"

DOT_SOURCE = """digraph Module_7_9_Adaptive_Perception {
    rankdir=TB;
    node [shape=box, style="rounded,filled", fillcolor="#1e293b", fontcolor="#f8fafc", color="#38bdf8", fontname="Segoe UI"];
    edge [color="#94a3b8", fontcolor="#cbd5e1", fontname="Segoe UI", fontsize=9];

    acq [label="decode_image_bytes() + normalize_frame()\\n(Screen / Mobile / Camera -> RGB VisualFrame)"];
    diff [label="detect_changed_regions()\\n(MAD + Contours + Cursor Filter + Scroll phaseCorrelate)"];
    qual [label="assess_frame_quality() + has_camera_text_signal()\\n(Laplacian Blur + Sobel Stroke Gate)"];
    router [label="PerceptionRouter.build_plan()\\n(Deterministic -> PerceptionPlan)"];
    qrouter [label="QuestionDependencyRouter.classify()\\n(Voice never waits for unrelated OCR)"];
    cache [label="SessionOCRCache\\n(OCRRegionState + Hash + SourceGen Invalidation)"];
    ocr [label="IncrementalOCREngine.process_frame()\\n(RapidOCRProvider det_limit=480, use_cls=False)"];
    worker [label="AsyncPerceptionPipeline._run_loop()\\n(LatestFrameBuffer max=2, drop stale)"];
    agg [label="ObservedStateAggregator.apply_observation()\\n(FreshnessManager + Stale Sequence Rejection)"];
    teach [label="Existing Teaching / Verification / Sarvam Streaming Voice"];

    acq -> diff [label="Screen"];
    acq -> qual [label="Camera"];
    diff -> router [label="ChangeAnalysisResult"];
    qual -> router [label="FrameQualityMetadata"];
    router -> ocr [label="TEXT required"];
    router -> teach [label="Skip OCR (geometric / unchanged)"];
    ocr -> cache [label="Lookup / Partial Invalidate / Upsert"];
    cache -> agg [label="CACHED_VERIFIED"];
    ocr -> agg [label="FRESH or UNAVAILABLE (no mock)"];
    worker -> ocr [label="Background non-blocking"];
    qrouter -> teach [label="CONTEXT_INDEPENDENT -> immediate"];
    qrouter -> ocr [label="NEEDS_FRESH_EVIDENCE"];
    agg -> teach [label="AggregatedObservedState"];
}
"""


def generate_graph_7_9() -> tuple[Path, Path]:
    """
    Input:
        None.

    Processing:
        1. Write the exact Module 7.9 DOT graph source to `docs/graphs/graph-7.9.dot`.
        2. Render a clean high-contrast PNG architecture flow diagram using Pillow
           so generation works reliably even when the Graphviz `dot` binary is absent.

    Output:
        tuple[Path, Path]:
            Paths to generated `(dot_path, png_path)`.

    Edge Cases Considered:
        - Creates parent directories automatically if missing.
    """
    DOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOT_PATH.write_text(DOT_SOURCE, encoding="utf-8")

    steps = [
        ("1. Frame Acquisition", "decode_image_bytes() + normalize_frame() -> VisualFrame"),
        ("2. Fast Analysis Branch", "Screen: detect_changed_regions() | Camera: assess_frame_quality() + Sobel gate"),
        ("3. Deterministic Routers", "PerceptionRouter.build_plan() + QuestionDependencyRouter.classify()"),
        ("4. Incremental OCR & Cache", "IncrementalOCREngine + SessionOCRCache (source_gen + region hash)"),
        ("5. Non-Blocking Worker", "AsyncPerceptionPipeline + LatestFrameBuffer (drop stale frames)"),
        ("6. Freshness Aggregator", "ObservedStateAggregator (rejects out-of-order seq; no ExpectedState copy)"),
        ("7. Teaching & Voice", "Verification + Sarvam LLM + Streaming Bulbul Voice (no OCR block)"),
    ]
    w, h = 1100, 900
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    font_title = ImageFont.load_default()
    draw.text((34, 24), "HunarVerse AI — Module 7.9 Adaptive Perception & Incremental OCR Flow", fill=(56, 189, 248), font=font_title)

    y = 75
    for idx, (title, sub) in enumerate(steps):
        box = (60, y, w - 60, y + 82)
        draw.rounded_rectangle(box, radius=12, fill=(30, 41, 59), outline=(56, 189, 248), width=2)
        draw.text((84, y + 18), title, fill=(248, 250, 252), font=font_title)
        draw.text((84, y + 46), sub, fill=(203, 213, 225), font=font_title)
        if idx < len(steps) - 1:
            mid_x = w // 2
            draw.line((mid_x, y + 82, mid_x, y + 108), fill=(148, 163, 184), width=3)
            draw.polygon([(mid_x - 7, y + 102), (mid_x + 7, y + 102), (mid_x, y + 112)], fill=(56, 189, 248))
        y += 112

    img.save(PNG_PATH, format="PNG")
    return DOT_PATH, PNG_PATH


if __name__ == "__main__":
    dp, pp = generate_graph_7_9()
    print(f"Generated: {dp.name}, {pp.name}")
