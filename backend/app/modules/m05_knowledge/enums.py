"""Enumerations for Module 5 knowledge types, roles, relationships, and coverage."""

from __future__ import annotations

from enum import StrEnum


class KnowledgeType(StrEnum):
    """Semantic category of a MultimodalKnowledgeUnit."""

    CONCEPT = "CONCEPT"
    DEFINITION = "DEFINITION"
    EXPLANATION = "EXPLANATION"
    PROCEDURE = "PROCEDURE"
    PROCEDURAL_STEP = "PROCEDURAL_STEP"
    REFERENCE_DEMONSTRATION = "REFERENCE_DEMONSTRATION"
    WORKED_EXAMPLE = "WORKED_EXAMPLE"
    FORMULA = "FORMULA"
    CODE_EXAMPLE = "CODE_EXAMPLE"
    EXPECTED_OUTCOME = "EXPECTED_OUTCOME"
    PREREQUISITE = "PREREQUISITE"
    COMMON_MISTAKE = "COMMON_MISTAKE"
    CORRECTION = "CORRECTION"
    CONSTRAINT = "CONSTRAINT"
    ASSESSMENT = "ASSESSMENT"
    SAFETY_WARNING = "SAFETY_WARNING"
    UNKNOWN = "UNKNOWN"


class InstructionalRole(StrEnum):
    """Pedagogical role of a knowledge unit for adaptive teaching and curricula."""

    FOUNDATIONAL = "FOUNDATIONAL"
    EXPLANATORY = "EXPLANATORY"
    DEMONSTRATIVE = "DEMONSTRATIVE"
    PRACTICE = "PRACTICE"
    ASSESSMENT = "ASSESSMENT"
    REMEDIAL = "REMEDIAL"
    ADVANCED = "ADVANCED"
    UNKNOWN = "UNKNOWN"


class KnowledgeRelationshipType(StrEnum):
    """Relationship classification between two candidate-related knowledge units."""

    EQUIVALENT = "EQUIVALENT"
    COMPLEMENTARY = "COMPLEMENTARY"
    CONTEXT_DEPENDENT = "CONTEXT_DEPENDENT"
    VALID_ALTERNATIVE = "VALID_ALTERNATIVE"
    POTENTIAL_CONTRADICTION = "POTENTIAL_CONTRADICTION"
    UNRELATED = "UNRELATED"
    UNCERTAIN = "UNCERTAIN"


class CoverageStatus(StrEnum):
    """Preliminary coverage assessment of supplied resources for a learning goal."""

    SUFFICIENT = "SUFFICIENT"
    PARTIAL = "PARTIAL"
    INSUFFICIENT = "INSUFFICIENT"
    UNKNOWN = "UNKNOWN"


class IndexStatus(StrEnum):
    """Publication lifecycle state of a FAISS index generation."""

    BUILDING = "BUILDING"
    PUBLISHED = "PUBLISHED"
    STALE = "STALE"
    FAILED = "FAILED"
