"""Versioned allowlisted registry of perception and mathematical verification tools."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np

from backend.app.modules.m08_skill_verification.schemas import VerificationToolSpecification

MathOpFn = Callable[[Any, Any, float], float]


def _clamp01(val: float) -> float:
    """
    Input:
        val (float): Raw calculated loss value.

    Processing:
        1. Raise `ValueError` on NaN or infinite outputs.
        2. Clamp safely into `[0.0, 1.0]`.

    Output:
        float: Numerically stable normalized loss in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Protects downstream aggregation from NaN/Inf propagation.
    """
    if math.isnan(val) or math.isinf(val):
        raise ValueError("Computed loss produced non-finite value.")
    return max(0.0, min(1.0, val))


def op_normalized_abs_error(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Expected numeric value.
        observed (Any): Actual observed numeric value.
        normalizer (float): Positive normalization denominator.

    Processing:
        1. Convert inputs to float and divide `abs(observed - expected)` by `normalizer`.

    Output:
        float: Clamped normalized absolute error in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Raises `ValueError` for non-positive normalizer or non-finite inputs.
    """
    if normalizer <= 0:
        raise ValueError("Normalizer must be positive.")
    return _clamp01(abs(float(observed) - float(expected)) / float(normalizer))


def op_ratio_deviation(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Expected non-zero reference ratio.
        observed (Any): Observed ratio.
        normalizer (float): Tolerance scale dividing the relative deviation.

    Processing:
        1. Compute `abs(observed - expected) / max(abs(expected), 1e-6) / normalizer`.

    Output:
        float: Clamped ratio deviation loss in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Guards against division by zero when `expected` is 0.
    """
    exp_f = float(expected)
    obs_f = float(observed)
    denom = max(abs(exp_f), 1e-6)
    return _clamp01((abs(obs_f - exp_f) / denom) / max(float(normalizer), 1e-6))


def op_angular_deviation(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Reference angle in degrees.
        observed (Any): Observed angle in degrees.
        normalizer (float): Normalization angle in degrees (e.g. 90.0 or 45.0).

    Processing:
        1. Compute smallest circular angular difference modulo 360 degrees.
        2. Normalize by `normalizer`.

    Output:
        float: Clamped angular deviation loss in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Correctly treats 359 deg and 1 deg as a 2-degree deviation.
    """
    diff = abs(float(observed) - float(expected)) % 360.0
    shortest = min(diff, 360.0 - diff)
    return _clamp01(shortest / max(float(normalizer), 1e-6))


def op_euclidean_distance(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Reference 2D/ND point sequence.
        observed (Any): Observed 2D/ND point sequence.
        normalizer (float): Reference distance scale (e.g. frame diagonal or pixel span).

    Processing:
        1. Convert sequences to float arrays and compute Euclidean L2 norm.

    Output:
        float: Normalized distance loss in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Raises `ValueError` on mismatched vector dimensions.
    """
    e_arr = np.asarray(expected, dtype=np.float64)
    o_arr = np.asarray(observed, dtype=np.float64)
    if e_arr.shape != o_arr.shape or e_arr.size == 0:
        raise ValueError("Euclidean distance requires non-empty equal-shape vectors.")
    return _clamp01(float(np.linalg.norm(o_arr - e_arr)) / max(float(normalizer), 1e-6))


def op_circularity_loss(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Target circularity (normally `1.0`).
        observed (Any): Measured contour circularity `4*pi*area / perimeter^2`.
        normalizer (float): Normalization scale (normally `1.0`).

    Processing:
        1. Compute `abs(expected - observed) / normalizer`.

    Output:
        float: Clamped circularity deviation loss in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Rejects negative/NaN values cleanly.
    """
    return _clamp01(abs(float(expected) - float(observed)) / max(float(normalizer), 1e-6))


def op_cv_uniformity_loss(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Maximum ideal coefficient of variation (typically `0.0`).
        observed (Any): Observed sequence of positive measurements (e.g. stitch lengths)
            or precomputed scalar CV.
        normalizer (float): Normalization ceiling (e.g. `0.5` or `1.0`).

    Processing:
        1. If `observed` is a list/sequence, compute `std / mean` safely.
        2. Normalize excess CV above `expected` into `[0.0, 1.0]`.

    Output:
        float: Normalized uniformity loss in `[0.0, 1.0]`.

    Edge Cases Considered:
        - Raises `ValueError` when fewer than 2 segments or zero mean prevents CV calculation.
    """
    if isinstance(observed, (list, tuple, np.ndarray)):
        arr = np.asarray(observed, dtype=np.float64)
        if arr.size < 2:
            raise ValueError("CV uniformity requires at least 2 measurements.")
        mean_val = float(np.mean(arr))
        if abs(mean_val) < 1e-6:
            raise ValueError("Mean measurement is too close to zero for CV.")
        cv_val = float(np.std(arr) / mean_val)
    else:
        cv_val = float(observed)
    return _clamp01(max(0.0, cv_val - float(expected)) / max(float(normalizer), 1e-6))


def op_boolean_mismatch(expected: Any, observed: Any, normalizer: float) -> float:
    """
    Input:
        expected (Any): Expected boolean or categorical label.
        observed (Any): Observed boolean or categorical label.
        normalizer (float): Unused (kept for uniform op signature).

    Processing:
        1. Compare case-insensitive stringified values when strings, else equality.

    Output:
        float: `0.0` when matched, `1.0` when mismatched.

    Edge Cases Considered:
        - Treats `True` == `True` and `"A"` == `"a"` consistently.
    """
    _ = normalizer
    if isinstance(expected, str) or isinstance(observed, str):
        matched = str(expected).strip().lower() == str(observed).strip().lower()
    else:
        matched = bool(expected == observed)
    return 0.0 if matched else 1.0


class VerificationToolRegistry:
    """Registry of validated perception tools and allowlisted declarative math operations."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Register built-in allowlisted mathematical operations and tool metadata.

        Output:
            None.

        Edge Cases Considered:
            - Strictly blocks unregistered or arbitrary dynamic expressions.
        """
        self._math_ops: dict[str, MathOpFn] = {
            "normalized_abs_error": op_normalized_abs_error,
            "ratio_deviation": op_ratio_deviation,
            "angular_deviation": op_angular_deviation,
            "euclidean_distance": op_euclidean_distance,
            "circularity_loss": op_circularity_loss,
            "cv_uniformity_loss": op_cv_uniformity_loss,
            "boolean_mismatch": op_boolean_mismatch,
        }
        self._specs: dict[str, VerificationToolSpecification] = {
            "cv.quality_assessor": VerificationToolSpecification(
                tool_id="cv.quality_assessor",
                description="Assesses Laplacian blur, brightness, and frame usability.",
                supported_feature_types=["image_quality"],
                supported_units=["variance", "intensity_0_255"],
                required_capabilities=["opencv"],
            ),
            "cv.contour_extractor": VerificationToolSpecification(
                tool_id="cv.contour_extractor",
                description="Extracts closed/open foreground contours and shape descriptors.",
                supported_feature_types=["contour", "circularity", "bbox"],
                supported_units=["px", "normalized_0_1", "ratio"],
                required_capabilities=["opencv"],
                supports_localization=True,
            ),
            "cv.handwriting_features": VerificationToolSpecification(
                tool_id="cv.handwriting_features",
                description="Constrained structural feature extractor for handwritten A/B.",
                supported_feature_types=["character_identity", "crossbar", "skeleton"],
                supported_units=["ratio", "boolean"],
                required_capabilities=["opencv"],
                supports_localization=True,
                limitations=[
                    "Constrained geometric prototype; not a general EMNIST neural classifier."
                ],
            ),
            "cv.stitch_segmenter": VerificationToolSpecification(
                tool_id="cv.stitch_segmenter",
                description="Constrained running-stitch segment detector under clean lighting.",
                supported_feature_types=["stitch_lengths", "stitch_gaps", "stitch_angle"],
                supported_units=["px", "degrees", "ratio"],
                required_capabilities=["opencv"],
                supports_localization=True,
                limitations=[
                    "Cannot infer thread tension, backside stitches, or mm scale without calib."
                ],
            ),
        }

    def get_math_op(self, name: str) -> MathOpFn | None:
        """
        Input:
            name (str): Operation identifier from a declarative `LossComponentSpecification`.

        Processing:
            1. Return allowlisted callable or None if unsupported.

        Output:
            MathOpFn | None: Registered math function or None.

        Edge Cases Considered:
            - Never evaluates arbitrary strings or imports external code.
        """
        return self._math_ops.get(name)

    def list_tools(self) -> list[VerificationToolSpecification]:
        """
        Input:
            None.

        Processing:
            1. Return copies of all registered tool specifications.

        Output:
            list[VerificationToolSpecification]: Registered tools catalog.

        Edge Cases Considered:
            - Safe read-only snapshot.
        """
        return [spec.model_copy(deep=True) for spec in self._specs.values()]

    def list_math_operations(self) -> list[str]:
        """
        Input:
            None.

        Processing:
            1. Return sorted names of allowlisted mathematical loss operations.

        Output:
            list[str]: Allowlisted DSL operation names.

        Edge Cases Considered:
            - Stable ordering for validation and diagnostics.
        """
        return sorted(self._math_ops.keys())
