"""Deterministic coordinate normalization, transforms, and spatial feature helpers."""

from __future__ import annotations

import math

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m04_ingestion.schemas import DetectedObject


def normalize_coordinates(
    bounding_box: tuple[float, float, float, float],
    image_width: int,
    image_height: int,
) -> tuple[float, float, float, float]:
    """
    Input:
        bounding_box (tuple[float, float, float, float]):
            Bounding box as `(x_min, y_min, x_max, y_max)` in original image pixels.
        image_width (int):
            Width of the original image in pixels.
        image_height (int):
            Height of the original image in pixels.

    Processing:
        1. Validate positive image dimensions.
        2. Validate all four coordinates are finite numbers.
        3. Validate ordering (`x_min < x_max`, `y_min < y_max`) and bounds
           within `[0, image_width]` and `[0, image_height]`.
        4. Divide horizontal coordinates by `image_width` and vertical by `image_height`.

    Output:
        tuple[float, float, float, float]:
            Normalized `(x_min, y_min, x_max, y_max)` in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Zero or negative image dimensions raise ValidationError.
        - Non-finite (`NaN`, `inf`) coordinates raise ValidationError.
        - Inverted or degenerate zero-area boxes raise ValidationError.
        - Out-of-bounds coordinates raise ValidationError.
    """
    if image_width <= 0 or image_height <= 0:
        raise ValidationError(
            message="Image dimensions must be positive integers.",
            details={"width": str(image_width), "height": str(image_height)},
        )

    x_min, y_min, x_max, y_max = bounding_box
    if not all(math.isfinite(val) for val in bounding_box):
        raise ValidationError(
            message="Bounding-box coordinates must be finite numbers.",
            details={"bounding_box": "non_finite"},
        )

    if x_min < 0 or y_min < 0 or x_max > image_width or y_max > image_height:
        raise ValidationError(
            message="Bounding-box coordinates lie outside image boundaries.",
            details={"bounding_box": "out_of_bounds"},
        )

    if x_min >= x_max or y_min >= y_max:
        raise ValidationError(
            message="Bounding box must have x_min < x_max and y_min < y_max.",
            details={"bounding_box": "invalid_ordering"},
        )

    return (
        round(x_min / image_width, 6),
        round(y_min / image_height, 6),
        round(x_max / image_width, 6),
        round(y_max / image_height, 6),
    )


def transform_box_to_original(
    box: tuple[float, float, float, float],
    scale_x: float,
    scale_y: float,
) -> tuple[float, float, float, float]:
    """
    Input:
        box (tuple[float, float, float, float]):
            Bounding box in resized image pixel coordinates.
        scale_x (float):
            Resize scale ratio (`processed_width / original_width`).
        scale_y (float):
            Resize scale ratio (`processed_height / original_height`).

    Processing:
        1. Validate positive finite scale factors.
        2. Divide x coordinates by `scale_x` and y coordinates by `scale_y`.

    Output:
        tuple[float, float, float, float]:
            Bounding box mapped back into original image pixel coordinates.

    Edge Cases Considered:
        - Rejects zero or negative scale factors cleanly.
    """
    if scale_x <= 0 or scale_y <= 0:
        raise ValidationError(message="Scale factors must be positive.")
    return (
        round(box[0] / scale_x, 3),
        round(box[1] / scale_y, 3),
        round(box[2] / scale_x, 3),
        round(box[3] / scale_y, 3),
    )


def extract_spatial_features(
    objects: list[DetectedObject],
    image_width: int,
    image_height: int,
) -> dict[str, float]:
    """
    Input:
        objects (list[DetectedObject]):
            Detected objects in original image pixel coordinates.
        image_width (int):
            Width of the image in pixels.
        image_height (int):
            Height of the image in pixels.

    Processing:
        1. Compute image-unit object count and normalized area ratio for detected objects.
        2. When two or more objects exist, compute pixel center distance between the
           first two detections.

    Output:
        dict[str, float]:
            Reusable uncalibrated spatial measurements (image pixels / ratios).

    Edge Cases Considered:
        - Returns `object_count=0.0` cleanly when no objects are detected.
        - Never claims measurements are calibrated physical units.
    """
    metrics: dict[str, float] = {"object_count": float(len(objects))}
    if not objects or image_width <= 0 or image_height <= 0:
        return metrics

    img_area = float(image_width * image_height)
    areas = [
        max(0.0, (o.bounding_box[2] - o.bounding_box[0]) * (o.bounding_box[3] - o.bounding_box[1]))
        for o in objects
    ]
    metrics["mean_area_ratio"] = round(sum(areas) / (len(areas) * img_area), 6)

    if len(objects) >= 2:
        b1, b2 = objects[0].bounding_box, objects[1].bounding_box
        c1 = ((b1[0] + b1[2]) / 2.0, (b1[1] + b1[3]) / 2.0)
        c2 = ((b2[0] + b2[2]) / 2.0, (b2[1] + b2[3]) / 2.0)
        dist = math.hypot(c2[0] - c1[0], c2[1] - c1[1])
        metrics["first_pair_center_distance_px"] = round(dist, 3)

    return metrics
