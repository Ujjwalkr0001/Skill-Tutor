"""Pillow-based image preprocessing, coordinate transform tracking, and quality checks."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m04_ingestion.enums import EvidenceQualityState
from backend.app.modules.m04_ingestion.schemas import ImageQualityMetadata


def evaluate_image_quality(
    image_path: Path,
    min_sharpness_score: float = 15.0,
    min_dimension: int = 200,
) -> ImageQualityMetadata:
    """
    Input:
        image_path (Path):
            Local path to an image or extracted video frame.
        min_sharpness_score (float):
            Minimum grayscale standard-deviation/edge variance threshold proxy.
        min_dimension (int):
            Minimum acceptable width or height in pixels.

    Processing:
        1. Open image via Pillow; return `FAILED` metadata on corruption.
        2. Measure width, height, and grayscale contrast/variance proxy.
        3. Flag low resolution and potential blurriness explicitly.

    Output:
        ImageQualityMetadata:
            Quality assessment with explicit limitations.

    Edge Cases Considered:
        - Handles corrupted or unreadable image files gracefully without crashing.
    """
    try:
        with Image.open(image_path) as img:
            width, height = img.size
            gray = img.convert("L")
            stat = ImageStat.Stat(gray)
            sharpness = round(float(stat.stddev[0]), 3)
    except (UnidentifiedImageError, OSError):
        return ImageQualityMetadata(
            width=0,
            height=0,
            is_corrupted=True,
            quality_state=EvidenceQualityState.FAILED,
            limitations=["Image file is corrupted or unreadable."],
        )

    limitations: list[str] = []
    is_low_res = width < min_dimension or height < min_dimension
    is_blurred = sharpness < min_sharpness_score

    if is_low_res:
        limitations.append(f"Low resolution image ({width}x{height}).")
    if is_blurred:
        limitations.append(f"Low sharpness/contrast proxy ({sharpness}).")

    state = (
        EvidenceQualityState.LOW_CONFIDENCE
        if (is_low_res or is_blurred)
        else EvidenceQualityState.AVAILABLE
    )
    return ImageQualityMetadata(
        width=width,
        height=height,
        sharpness_score=sharpness,
        is_blurred=is_blurred,
        is_low_resolution=is_low_res,
        is_corrupted=False,
        quality_state=state,
        limitations=limitations,
    )


def preprocess_image(
    source_path: Path,
    output_path: Path,
    max_dimension: int = 1920,
) -> dict[str, float | int | str]:
    """
    Input:
        source_path (Path):
            Path to original image file.
        output_path (Path):
            Destination path for preprocessed RGB image.
        max_dimension (int):
            Maximum width or height allowed after resizing.

    Processing:
        1. Open image, apply EXIF orientation correction, and convert to RGB.
        2. Resize proportionally only if max(width, height) exceeds `max_dimension`.
        3. Save processed image and return transformation history (`scale_x`, `scale_y`).

    Output:
        dict[str, float | int | str]:
            Transformation metadata mapping processed coordinates back to original pixels.

    Edge Cases Considered:
        - Raises ValidationError if source image is corrupted.
        - Preserves exact original dimensions when already within `max_dimension`.
    """
    try:
        with Image.open(source_path) as img:
            oriented = ImageOps.exif_transpose(img).convert("RGB")
            orig_w, orig_h = oriented.size
            processed = oriented.copy()
            if max(orig_w, orig_h) > max_dimension:
                processed.thumbnail((max_dimension, max_dimension))
            proc_w, proc_h = processed.size
            output_path.parent.mkdir(parents=True, exist_ok=True)
            processed.save(output_path, format="PNG")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError(
            message="Image could not be decoded during preprocessing.",
            details={"image": "corrupted"},
        ) from exc

    return {
        "original_width": orig_w,
        "original_height": orig_h,
        "processed_width": proc_w,
        "processed_height": proc_h,
        "scale_x": round(proc_w / orig_w, 6),
        "scale_y": round(proc_h / orig_h, 6),
        "color_space": "RGB",
    }
