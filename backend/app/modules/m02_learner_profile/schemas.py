"""Pydantic v2 request, response, and context schemas for Module 2."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.app.modules.m02_learner_profile.enums import (
    ConnectivityPreference,
    ExplanationDetail,
    GoalStatus,
    LearningModality,
    SkillLevel,
    SpeakingPace,
)


class AccessibilityPreferences(BaseModel):
    """Structured accessibility settings for inclusive learner UX."""

    high_contrast: bool = Field(default=False)
    large_text: bool = Field(default=False)
    captions_enabled: bool = Field(default=True)
    audio_descriptions: bool = Field(default=False)


class LearnerCreateRequest(BaseModel):
    """Request payload for registering a new learner account."""

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(..., min_length=1, max_length=120)
    preferred_language: str = Field(default="hi-IN", min_length=2, max_length=20)
    secondary_languages: list[str] = Field(default_factory=list)


class LoginRequest(BaseModel):
    """Request payload for authenticating a learner."""

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """Bearer access token response returned after login or registration."""

    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int


class LearnerResponse(BaseModel):
    """Public learner identity response (never contains password hashes)."""

    model_config = ConfigDict(from_attributes=True)

    learner_id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class LearnerRegistrationResponse(BaseModel):
    """Response returned upon successful learner registration."""

    learner: LearnerResponse
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int


class PreferenceUpdateRequest(BaseModel):
    """Partial update payload for learner preferences."""

    preferred_language: str | None = Field(default=None, min_length=2, max_length=20)
    secondary_languages: list[str] | None = None
    speaking_pace: SpeakingPace | None = None
    explanation_detail: ExplanationDetail | None = None
    preferred_learning_modality: LearningModality | None = None
    daily_available_minutes: int | None = None
    learning_days_per_week: int | None = None
    accessibility_preferences: AccessibilityPreferences | None = None
    connectivity_preference: ConnectivityPreference | None = None


class PreferenceResponse(BaseModel):
    """Stored learner preferences response with computed weekly availability."""

    learner_id: uuid.UUID
    preferred_language: str
    secondary_languages: list[str]
    speaking_pace: SpeakingPace
    explanation_detail: ExplanationDetail
    preferred_learning_modality: LearningModality
    daily_available_minutes: int
    learning_days_per_week: int
    weekly_available_minutes: int
    accessibility_preferences: AccessibilityPreferences
    connectivity_preference: ConnectivityPreference
    updated_at: datetime


class LearningGoalCreateRequest(BaseModel):
    """Request payload for creating a new skill learning goal."""

    skill_name: str = Field(..., max_length=120)
    goal_description: str = Field(default="", max_length=1000)
    self_reported_skill_level: SkillLevel = Field(default=SkillLevel.UNKNOWN)
    desired_skill_level: SkillLevel = Field(default=SkillLevel.INTERMEDIATE)
    prior_experience_notes: str = Field(default="", max_length=1000)
    learning_objective: str = Field(..., max_length=500)
    priority: int = Field(default=1, ge=1, le=5)


class LearningGoalUpdateRequest(BaseModel):
    """Partial update payload for an existing learning goal."""

    goal_description: str | None = Field(default=None, max_length=1000)
    self_reported_skill_level: SkillLevel | None = None
    desired_skill_level: SkillLevel | None = None
    prior_experience_notes: str | None = Field(default=None, max_length=1000)
    learning_objective: str | None = Field(default=None, max_length=500)
    priority: int | None = Field(default=None, ge=1, le=5)
    status: GoalStatus | None = None


class LearningGoalResponse(BaseModel):
    """Public representation of a learner's skill learning goal."""

    model_config = ConfigDict(from_attributes=True)

    goal_id: uuid.UUID
    learner_id: uuid.UUID
    skill_name: str
    goal_description: str
    self_reported_skill_level: SkillLevel
    desired_skill_level: SkillLevel
    prior_experience_notes: str
    learning_objective: str
    priority: int
    status: GoalStatus
    created_at: datetime
    updated_at: datetime


class ConsentUpdateRequest(BaseModel):
    """Partial update payload for privacy and media consent preferences."""

    microphone_preference: bool | None = None
    camera_preference: bool | None = None
    screen_sharing_preference: bool | None = None
    recording_preference: bool | None = None


class ConsentResponse(BaseModel):
    """Stored consent preferences response."""

    model_config = ConfigDict(from_attributes=True)

    learner_id: uuid.UUID
    microphone_preference: bool
    camera_preference: bool
    screen_sharing_preference: bool
    recording_preference: bool
    updated_at: datetime


class LearnerContext(BaseModel):
    """Read-model aggregate consumed by future AI, GraphRAG, and teaching modules."""

    learner_id: uuid.UUID
    display_name: str
    goal_id: uuid.UUID
    skill_name: str
    learning_objective: str
    preferred_language: str
    secondary_languages: list[str]
    self_reported_skill_level: SkillLevel
    desired_skill_level: SkillLevel
    prior_experience_notes: str
    is_mastery_verified: bool = Field(
        default=False,
        description="Always False in Module 2; self-reported level is not verified mastery.",
    )
    speaking_pace: SpeakingPace
    explanation_detail: ExplanationDetail
    daily_available_minutes: int
    learning_days_per_week: int
    weekly_available_minutes: int
    preferred_learning_modality: LearningModality
    accessibility_preferences: AccessibilityPreferences
    connectivity_preference: ConnectivityPreference


class DeactivationResponse(BaseModel):
    """Response confirming learner account deactivation."""

    learner_id: uuid.UUID
    status: str
    detail: str
