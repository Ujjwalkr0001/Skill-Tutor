"""Searchable capability index extending Module 08 VerificationToolRegistry."""

from __future__ import annotations

from backend.app.modules.m08_skill_verification.enums import CriterionValidationStatus
from backend.app.modules.m09_skill_generalization.schemas import CapabilityMetadata


class CapabilityRegistry:
    """Extensible registry describing exact semantic capabilities of approved local tools."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Register validated local CPU OpenCV capabilities usable across unfamiliar skills.

        Output:
            None.

        Edge Cases Considered:
            - Zero auto-installed dependencies or unapproved cloud models.
        """
        self.version = "1.0.0"
        self._tools: dict[str, CapabilityMetadata] = {
            "cv.quality_assessor": CapabilityMetadata(
                tool_id="cv.quality_assessor",
                capabilities=["assess_frame_quality"],
                supported_feature_types=["CUSTOM_VALIDATED_FEATURE", "image_quality"],
                input_types=["rgb_frame"],
                output_types=["quality_metrics"],
                coordinate_space="normalized_0_1",
                supports_localization=False,
                estimated_latency_ms=4.0,
            ),
            "cv.adaptive_threshold": CapabilityMetadata(
                tool_id="cv.adaptive_threshold",
                capabilities=["foreground_segmentation"],
                supported_feature_types=["BOUNDARY", "CONTOUR"],
                input_types=["rgb_frame"],
                output_types=["binary_mask"],
                coordinate_space="image_pixels",
                supports_localization=True,
                estimated_latency_ms=5.0,
                limitations=["Requires sufficient foreground-background contrast."],
            ),
            "cv.contour_extractor": CapabilityMetadata(
                tool_id="cv.contour_extractor",
                capabilities=["extract_closed_contours", "compute_circularity"],
                supported_feature_types=["CONTOUR", "SHAPE", "CURVATURE"],
                input_types=["binary_mask"],
                output_types=["contour_set"],
                coordinate_space="image_pixels",
                supports_localization=True,
                estimated_latency_ms=6.0,
                limitations=["Sensitive to heavy background clutter without ROI cropping."],
            ),
            "cv.polygon_corner_extractor": CapabilityMetadata(
                tool_id="cv.polygon_corner_extractor",
                capabilities=["approximate_polygon", "detect_corners"],
                supported_feature_types=["CORNER", "EDGE", "SHAPE"],
                input_types=["contour_set"],
                output_types=["polygon_vertices"],
                coordinate_space="normalized_0_1",
                supports_localization=True,
                estimated_latency_ms=4.0,
                limitations=["Rounded or occluded corners reduce vertex count accuracy."],
            ),
            "cv.alignment_geometry": CapabilityMetadata(
                tool_id="cv.alignment_geometry",
                capabilities=["compute_alignment_geometry", "compute_symmetry_score"],
                supported_feature_types=["ALIGNMENT", "DISTANCE", "ANGLE", "SYMMETRY"],
                input_types=["contour_set", "polygon_vertices", "binary_mask"],
                output_types=["geometric_metrics"],
                coordinate_space="normalized_0_1",
                supports_localization=True,
                estimated_latency_ms=5.0,
                limitations=["Relative pixel/normalized ratios only without calibration."],
            ),
            "cv.color_region_extractor": CapabilityMetadata(
                tool_id="cv.color_region_extractor",
                capabilities=["extract_color_regions"],
                supported_feature_types=["COLOR"],
                input_types=["rgb_frame"],
                output_types=["color_regions"],
                coordinate_space="image_pixels",
                supports_localization=True,
                estimated_latency_ms=8.0,
                limitations=["Affected by strong warm/cool ambient lighting shifts."],
            ),
            "cv.handwriting_features": CapabilityMetadata(
                tool_id="cv.handwriting_features",
                capabilities=["extract_handwriting_structure"],
                supported_feature_types=["CHARACTER_IDENTITY"],
                input_types=["rgb_frame"],
                output_types=["handwriting_features"],
                coordinate_space="normalized_0_1",
                supports_localization=True,
                validation_status=CriterionValidationStatus.PROVISIONAL,
                limitations=["Protected M08 structural prototype; not general OCR."],
            ),
        }

    def list_capabilities(self) -> list[CapabilityMetadata]:
        """
        Input:
            None.

        Processing:
            1. Return defensive copies of all registered capability descriptors.

        Output:
            list[CapabilityMetadata]: Registered capabilities snapshot.

        Edge Cases Considered:
            - Prevents external callers from mutating registry state.
        """
        return [c.model_copy(deep=True) for c in self._tools.values()]

    def get_tool(self, tool_id: str) -> CapabilityMetadata | None:
        """
        Input:
            tool_id (str): Registered tool identifier.

        Processing:
            1. Lookup and return a copy if present.

        Output:
            CapabilityMetadata | None: Capability descriptor or None.

        Edge Cases Considered:
            - Unknown IDs return None safely.
        """
        meta = self._tools.get(tool_id)
        return meta.model_copy(deep=True) if meta is not None else None

    def find_by_capability(
        self,
        capability: str,
        available_modalities: list[str],
    ) -> list[CapabilityMetadata]:
        """
        Input:
            capability (str): Exact semantic capability name required by a feature.
            available_modalities (list[str]): Currently available sensor modalities.

        Processing:
            1. Match registered tools exposing the exact capability.
            2. Filter by sensor modality compatibility.

        Output:
            list[CapabilityMetadata]: Compatible registered tools sorted by latency.

        Edge Cases Considered:
            - Never substitutes unrelated capabilities via fuzzy guesses.
        """
        mods = set(available_modalities)
        matches = [
            meta.model_copy(deep=True)
            for meta in self._tools.values()
            if capability in meta.capabilities and set(meta.required_modalities).issubset(mods)
        ]
        return sorted(matches, key=lambda m: m.estimated_latency_ms)
