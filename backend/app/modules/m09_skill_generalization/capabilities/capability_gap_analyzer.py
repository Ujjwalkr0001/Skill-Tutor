"""Capability gap analysis and offline capability expansion proposals."""

from __future__ import annotations

from backend.app.modules.m09_skill_generalization.capabilities.capability_index import (
    CapabilityRegistry,
)
from backend.app.modules.m09_skill_generalization.enums import CapabilityStatus, GapReason
from backend.app.modules.m09_skill_generalization.schemas import (
    CapabilityExpansionProposal,
    CapabilityGap,
    CapabilityGapReport,
    ExecutionEnvironment,
    FeatureRequirement,
)


def analyze_capability_gaps(
    requirements: list[FeatureRequirement],
    registry: CapabilityRegistry,
    environment: ExecutionEnvironment,
) -> CapabilityGapReport:
    """
    Input:
        requirements (list[FeatureRequirement]):
            Discovered features with required capabilities, modalities, and calibration.
        registry (CapabilityRegistry):
            Allowlisted searchable capability index.
        environment (ExecutionEnvironment):
            Available sensors, compute tier, and calibration availability.

    Processing:
        1. Flag explicitly unobservable features as `UNOBSERVABLE_WITH_CURRENT_SENSORS`.
        2. Check calibration requirements before marking a feature directly supported.
        3. Resolve exact capability matches (1 tool -> `DIRECTLY_SUPPORTED`,
           >1 tools -> `SUPPORTED_BY_TOOL_COMPOSITION`).
        4. Record structured `CapabilityGap` entries for every missing capability.

    Output:
        CapabilityGapReport:
            Supported/composed feature maps, statuses, gaps, and `all_critical_supported`.

    Edge Cases Considered:
        - Empty requirements return a clean empty report.
        - Missing calibration is never silently treated as calibrated mm/cm accuracy.
    """
    supported: list[str] = []
    composed: dict[str, list[str]] = {}
    statuses: dict[str, CapabilityStatus] = {}
    gaps: list[CapabilityGap] = []
    all_critical_ok = True

    for req in requirements:
        if req.observable is False:
            statuses[req.feature_id] = CapabilityStatus.UNOBSERVABLE_WITH_CURRENT_SENSORS
            gaps.append(
                CapabilityGap(
                    feature_id=req.feature_id,
                    semantic_name=req.semantic_name,
                    status=CapabilityStatus.UNOBSERVABLE_WITH_CURRENT_SENSORS,
                    reason=GapReason.MISSING_SENSOR,
                    missing_capability=(
                        req.required_capabilities[0]
                        if req.required_capabilities
                        else req.semantic_name
                    ),
                    detail=(
                        req.limitations[0]
                        if req.limitations
                        else "Required physical property is unobservable with current sensors."
                    ),
                )
            )
            if req.critical:
                all_critical_ok = False
            continue

        if req.calibration_requirements and not environment.has_reference_calibration:
            statuses[req.feature_id] = CapabilityStatus.SUPPORTED_WITH_CALIBRATION
            gaps.append(
                CapabilityGap(
                    feature_id=req.feature_id,
                    semantic_name=req.semantic_name,
                    status=CapabilityStatus.SUPPORTED_WITH_CALIBRATION,
                    reason=GapReason.MISSING_CALIBRATION,
                    missing_capability="reference_scale_calibration",
                    detail=(
                        "Exact physical unit measurement requires a known reference scale "
                        "or camera intrinsics."
                    ),
                )
            )
            if req.critical:
                all_critical_ok = False
            continue

        matched_tools: list[str] = []
        missing_caps: list[str] = []
        for cap in req.required_capabilities:
            found = registry.find_by_capability(cap, environment.available_modalities)
            if found:
                tid = found[0].tool_id
                if tid not in matched_tools:
                    matched_tools.append(tid)
            else:
                missing_caps.append(cap)

        if missing_caps:
            status = (
                CapabilityStatus.SUPPORTED_WITH_ADDITIONAL_MODALITY
                if not set(req.required_modalities).issubset(set(environment.available_modalities))
                else CapabilityStatus.REQUIRES_NEW_TOOL
            )
            reason = (
                GapReason.MISSING_SENSOR
                if status == CapabilityStatus.SUPPORTED_WITH_ADDITIONAL_MODALITY
                else GapReason.MISSING_ALGORITHM
            )
            statuses[req.feature_id] = status
            gaps.append(
                CapabilityGap(
                    feature_id=req.feature_id,
                    semantic_name=req.semantic_name,
                    status=status,
                    reason=reason,
                    missing_capability=missing_caps[0],
                    detail=f"Missing registered capability(ies): {', '.join(missing_caps)}.",
                )
            )
            if req.critical:
                all_critical_ok = False
        elif len(matched_tools) == 1:
            statuses[req.feature_id] = CapabilityStatus.DIRECTLY_SUPPORTED
            supported.append(req.feature_id)
        else:
            statuses[req.feature_id] = CapabilityStatus.SUPPORTED_BY_TOOL_COMPOSITION
            supported.append(req.feature_id)
            composed[req.feature_id] = matched_tools

    return CapabilityGapReport(
        supported_features=supported,
        composed_features=composed,
        feature_statuses=statuses,
        gaps=gaps,
        all_critical_supported=all_critical_ok,
    )


def build_expansion_proposals(
    gap_report: CapabilityGapReport,
) -> list[CapabilityExpansionProposal]:
    """
    Input:
        gap_report (CapabilityGapReport): Detected capability gaps from analysis.

    Processing:
        1. Create offline, `NOT_APPROVED` capability expansion proposals for each gap.
        2. Never download models, install packages, or activate tools automatically.

    Output:
        list[CapabilityExpansionProposal]: Structured offline proposals for developer review.

    Edge Cases Considered:
        - Returns empty list cleanly when all required features are supported.
    """
    proposals: list[CapabilityExpansionProposal] = []
    for gap in gap_report.gaps:
        if gap.reason == GapReason.MISSING_SENSOR:
            candidates = ["alternate camera viewpoint", "dedicated depth/force sensor"]
        elif gap.reason == GapReason.MISSING_CALIBRATION:
            candidates = ["ArUco/ruler reference marker", "checkerboard camera intrinsics"]
        else:
            candidates = [
                "lightweight OpenCV algorithm",
                "CPU-compatible pretrained segmentation/keypoint model",
            ]
        proposals.append(
            CapabilityExpansionProposal(
                missing_capability=gap.missing_capability,
                required_feature=gap.semantic_name,
                candidate_approaches=candidates,
                hardware_requirement="local_cpu",
                requires_additional_data=True,
                requires_domain_validation=True,
                deployment_status="NOT_APPROVED",
                limitations=[gap.detail],
            )
        )
    return proposals
