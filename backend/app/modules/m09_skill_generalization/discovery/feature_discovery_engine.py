"""Skill-agnostic feature discovery from learning objectives and success criteria."""

from __future__ import annotations

import re

from backend.app.modules.m09_skill_generalization.enums import FeatureCategory
from backend.app.modules.m09_skill_generalization.schemas import (
    FeatureRequirement,
    LearningObjectiveInput,
)

# Capability cues describe observable properties — NEVER skill names!
_OBSERVABILITY_DENY_PATTERNS: tuple[tuple[str, str, str], ...] = (
    (r"\b(internal thickness|opaque interior|hidden layer|inside wall)\b", "internal_thickness",
     "Internal geometry of opaque objects cannot be observed by an ordinary RGB camera."),
    (r"\b(thread tension|backside stitch|underside seam|force|weight|mass)\b", "tactile_property",
     "Force, tension, mass, and hidden underside structure are unobservable via RGB camera."),
    (r"\b(temperature|heat|voltage|current|humidity)\b", "physical_sensor_reading",
     "Thermal or electrical measurements require dedicated non-visual sensors."),
)


def _has_any(text: str, patterns: tuple[str, ...]) -> bool:
    """
    Input:
        text (str): Lowercased combined objective and success criteria text.
        patterns (tuple[str, ...]): Regex cue patterns describing an observable property.

    Processing:
        1. Return True when any pattern matches the text.

    Output:
        bool: Match indicator.

    Edge Cases Considered:
        - Empty text returns False cleanly.
    """
    return any(re.search(p, text) for p in patterns)


def discover_required_features(objective: LearningObjectiveInput) -> list[FeatureRequirement]:
    """
    Input:
        objective (LearningObjectiveInput):
            Source-grounded objective text, success criteria, modalities, and calibration flags.

    Processing:
        1. Combine objective text and success criteria into a normalized inspection string.
        2. Always include frame usability (`image_quality`) as the root prerequisite.
        3. Detect unobservable tactile/internal/sensor requirements explicitly without
           fabricating visual substitutes.
        4. Discover reusable geometric/visual feature requirements (contour, polygon corners,
           distance/alignment, orientation angle, symmetry, circularity, color regions)
           strictly from observable cues — zero skill-name conditionals.

    Output:
        list[FeatureRequirement]: Ordered list of discovered feature requirements.

    Edge Cases Considered:
        - Empty objective text still returns `image_quality` and flags missing source evidence.
        - Never branches on `skill_id` or skill names (e.g. `origami`, `rangoli`).
    """
    combined = " ".join([objective.objective_text, *objective.success_criteria]).lower().strip()
    evidence = list(objective.source_evidence_ids)
    modalities = list(objective.available_modalities) or ["rgb_camera"]
    features: list[FeatureRequirement] = [
        FeatureRequirement(
            feature_id="frame_quality",
            semantic_name="camera_frame_quality",
            feature_type=FeatureCategory.CUSTOM_VALIDATED_FEATURE.value,
            description="Verify frame sharpness and brightness before feature extraction.",
            required_modalities=modalities,
            required_capabilities=["assess_frame_quality"],
            critical=True,
            observable=True,
            source_evidence_ids=evidence,
        )
    ]

    # 1. Detect properties unobservable by standard RGB camera
    for pattern, name, reason in _OBSERVABILITY_DENY_PATTERNS:
        if re.search(pattern, combined):
            features.append(
                FeatureRequirement(
                    feature_id=f"unobservable_{name}",
                    semantic_name=name,
                    feature_type=FeatureCategory.FUNCTIONAL_OUTCOME.value,
                    description=f"Unobservable property detected: {name}.",
                    required_modalities=["depth_or_tactile_sensor"],
                    required_capabilities=[f"measure_{name}"],
                    critical=True,
                    observable=False,
                    source_evidence_ids=evidence,
                    limitations=[reason],
                )
            )

    need_contour = _has_any(
        combined,
        (
            r"\b(shape\w*|contour\w*|boundar\w*|outline\w*|polygon\w*|triangle|square|rectangle)\b",
            r"\b(circle|circular\w*|round|corner\w*|vert(?:ex|ices)|edge\w*|fold\w*)\b",
            r"\b(align\w*|symmetr\w*)\b",
        ),
    )
    need_corners = _has_any(
        combined,
        (r"\b(corner\w*|vert(?:ex|ices)|triangle|square|rectangle|polygon\w*|fold\w*|align\w*)\b",),
    )
    need_alignment = _has_any(
        combined,
        (r"\b(align\w*|match corner|opposite corner|distance|spacing)\b",),
    )
    need_angle = _has_any(
        combined,
        (r"\b(angle\w*|tilt\w*|orientation|straight|parallel|perpendicular|edge\w*)\b",),
    )
    need_symmetry = _has_any(combined, (r"\b(symmetr\w*|mirror\w*|balanced\s+pattern|radial)\b",))
    need_circle = _has_any(combined, (r"\b(circle|circular\w*|round)\b",))
    need_color = _has_any(combined, (r"\b(color|colour|hue|shade|red|blue|green|yellow)\b",))
    need_calib = _has_any(
        combined, (r"\b(\d+\s*mm|\d+\s*cm|millimeter|centimeter|exact length|exact size)\b",)
    )

    if need_contour:
        features.append(
            FeatureRequirement(
                feature_id="foreground_contour",
                semantic_name="primary_boundary_contour",
                feature_type=FeatureCategory.CONTOUR.value,
                description="Foreground binary mask and external boundary contour.",
                measurement_unit="px",
                coordinate_space="image_pixels",
                required_modalities=["rgb_camera"],
                required_capabilities=["foreground_segmentation", "extract_closed_contours"],
                dependencies=["frame_quality"],
                critical=True,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_circle:
        features.append(
            FeatureRequirement(
                feature_id="contour_circularity",
                semantic_name="circularity",
                feature_type=FeatureCategory.CURVATURE.value,
                description="Contour circularity score `4*pi*area / perimeter^2`.",
                expected_value_reference="circularity",
                measurement_unit="ratio",
                coordinate_space="normalized_0_1",
                required_modalities=["rgb_camera"],
                required_capabilities=["extract_closed_contours", "compute_circularity"],
                dependencies=["foreground_contour"],
                critical=False,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_corners:
        features.append(
            FeatureRequirement(
                feature_id="polygon_corners",
                semantic_name="corner_count_and_positions",
                feature_type=FeatureCategory.CORNER.value,
                description="Approximated polygon vertex count and normalized corner coordinates.",
                expected_value_reference="corner_count",
                measurement_unit="count",
                coordinate_space="normalized_0_1",
                required_modalities=["rgb_camera"],
                required_capabilities=["approximate_polygon", "detect_corners"],
                dependencies=["foreground_contour"],
                critical=True,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_alignment:
        features.append(
            FeatureRequirement(
                feature_id="corner_alignment",
                semantic_name="corner_alignment_distance",
                feature_type=FeatureCategory.ALIGNMENT.value,
                description="Normalized distance between key detected corners/boundary sides.",
                expected_value_reference="alignment_distance",
                measurement_unit="ratio",
                coordinate_space="normalized_0_1",
                required_modalities=["rgb_camera"],
                required_capabilities=["compute_alignment_geometry"],
                dependencies=["polygon_corners" if need_corners else "foreground_contour"],
                critical=False,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_angle:
        features.append(
            FeatureRequirement(
                feature_id="dominant_orientation",
                semantic_name="dominant_edge_angle_deg",
                feature_type=FeatureCategory.ANGLE.value,
                description="Dominant edge/axis orientation angle in degrees.",
                expected_value_reference="orientation_deg",
                measurement_unit="degrees",
                coordinate_space="normalized_0_1",
                required_modalities=["rgb_camera"],
                required_capabilities=["compute_alignment_geometry"],
                dependencies=["foreground_contour"],
                critical=False,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_symmetry:
        features.append(
            FeatureRequirement(
                feature_id="bilateral_symmetry",
                semantic_name="symmetry_score",
                feature_type=FeatureCategory.SYMMETRY.value,
                description="Horizontal bilateral IoU symmetry score of the foreground mask.",
                expected_value_reference="symmetry_score",
                measurement_unit="ratio",
                coordinate_space="normalized_0_1",
                required_modalities=["rgb_camera"],
                required_capabilities=["compute_symmetry_score"],
                dependencies=["foreground_contour"],
                critical=False,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_color:
        features.append(
            FeatureRequirement(
                feature_id="color_regions",
                semantic_name="dominant_color_region_count",
                feature_type=FeatureCategory.COLOR.value,
                description="Detected distinct chromatic foreground regions in HSV space.",
                expected_value_reference="color_region_count",
                measurement_unit="count",
                coordinate_space="image_pixels",
                required_modalities=["rgb_camera"],
                required_capabilities=["extract_color_regions"],
                dependencies=["frame_quality"],
                critical=False,
                observable=True,
                source_evidence_ids=evidence,
            )
        )

    if need_calib:
        features.append(
            FeatureRequirement(
                feature_id="physical_scale_measurement",
                semantic_name="calibrated_physical_dimension",
                feature_type=FeatureCategory.SIZE.value,
                description="Absolute physical size in mm/cm requiring reference calibration.",
                measurement_unit="mm",
                coordinate_space="calibrated_world_mm",
                required_modalities=["rgb_camera"],
                required_capabilities=["measure_calibrated_length"],
                dependencies=["foreground_contour"] if need_contour else ["frame_quality"],
                critical=True,
                observable=True,
                calibration_requirements=["reference_scale_object_or_camera_intrinsics"],
                source_evidence_ids=evidence,
                limitations=["Pixel ratios cannot establish exact mm/cm without calibration."],
            )
        )

    return features
