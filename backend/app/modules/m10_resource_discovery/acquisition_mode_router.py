"""Routes resource acquisition strictly across USER_PROVIDED, AUTONOMOUS, and HYBRID modes."""

from __future__ import annotations

from backend.app.modules.m10_resource_discovery.schemas import ResourceAcquisitionMode


def resolve_resource_acquisition_mode(
    user_provided_resource_ids: list[str],
    request_extra_search: bool = False,
    is_supplementary_call: bool = False,
) -> ResourceAcquisitionMode:
    """
    Input:
        user_provided_resource_ids (list[str]):
            Existing resource IDs supplied by the learner.
        request_extra_search (bool):
            Explicit learner request for additional web/video discovery alongside their files.
        is_supplementary_call (bool):
            True when invoked by a later module via `discover_supplementary_resources()`.

    Processing:
        1. If no resources are provided, return `AUTONOMOUS_RESOURCE_DISCOVERY`.
        2. If resources are provided AND (`request_extra_search` or `is_supplementary_call`),
           return `HYBRID_RESOURCE_DISCOVERY`.
        3. Otherwise return `USER_PROVIDED_RESOURCES` (no unnecessary searching).

    Output:
        ResourceAcquisitionMode: Selected deterministic acquisition mode.

    Edge Cases Considered:
        - Strictly enforces developer clarification: HYBRID runs only on explicit request
          or supplementary discovery calls from later modules.
    """
    has_resources = any(rid.strip() for rid in user_provided_resource_ids)
    if not has_resources:
        return ResourceAcquisitionMode.AUTONOMOUS_RESOURCE_DISCOVERY
    if request_extra_search or is_supplementary_call:
        return ResourceAcquisitionMode.HYBRID_RESOURCE_DISCOVERY
    return ResourceAcquisitionMode.USER_PROVIDED_RESOURCES
