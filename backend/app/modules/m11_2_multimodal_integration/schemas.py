"""Typed contracts for Module 11.2 acquisition capabilities and real artifact validation."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m11_curriculum_planning.schemas import AcquisitionState


class AcquisitionCapabilityContract(BaseModel):
    """Describes which modalities can actually be acquired for a resource."""

    resource_id: str
    detected_mime_type: str | None = None
    available_modalities: list[str] = Field(default_factory=list)
    accessible_modalities: list[str] = Field(default_factory=list)
    acquisition_method: str = "unknown"
    permission_status: str = "unknown"
    licensing_status: str = "unknown"
    limitations: list[str] = Field(default_factory=list)


class ArtifactValidationRecord(BaseModel):
    """Verifies an extracted artifact actually exists and is decodable on disk."""

    artifact_id: str
    resource_id: str
    modality: str
    mime_type: str | None = None
    storage_key: str | None = None
    content_hash: str | None = None
    is_readable: bool = False
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    source_provenance: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


class MultimodalIntegrationResult(BaseModel):
    """Real Module 03 + Module 04 + Module 05 integration outcome."""

    run_id: str = Field(default_factory=lambda: f"m112_{uuid.uuid4().hex[:10]}")
    resource_id: str
    resource_version_id: str
    acquisition_state: AcquisitionState
    capability: AcquisitionCapabilityContract
    validated_artifacts: list[ArtifactValidationRecord] = Field(default_factory=list)
    reference_frame_count: int = 0
    knowledge_chunk_count: int = 0
    knowledge_unit_ids: list[str] = Field(default_factory=list)
    cached_reuse: bool = False
    supplementary_triggered: bool = False
    limitations: list[str] = Field(default_factory=list)
