"""Core ontology enums and lifecycle states for Module 6 procedural knowledge graphs."""

from __future__ import annotations

from enum import StrEnum


class CoreNodeType(StrEnum):
    """Stable core ontology node labels persisted in Neo4j."""

    SKILL = "Skill"
    CONCEPT = "Concept"
    PROCEDURE = "Procedure"
    PRACTICAL_TASK = "PracticalTask"
    PRACTICAL_STEP = "PracticalStep"
    TOOL = "Tool"
    MATERIAL = "Material"
    APPLICATION = "Application"
    UI_ELEMENT = "UIElement"
    ACTION = "Action"
    PRECONDITION = "Precondition"
    POSTCONDITION = "Postcondition"
    EXPECTED_STATE = "ExpectedState"
    SUCCESS_CRITERION = "SuccessCriterion"
    COMMON_MISTAKE = "CommonMistake"
    CORRECTION = "Correction"
    CONSTRAINT = "Constraint"
    SAFETY_CONSTRAINT = "SafetyConstraint"
    ASSESSMENT_CRITERION = "AssessmentCriterion"
    REFERENCE_DEMONSTRATION = "ReferenceDemonstration"
    KNOWLEDGE_UNIT = "KnowledgeUnit"
    SOURCE = "Source"
    EVIDENCE = "Evidence"


class CoreRelationshipType(StrEnum):
    """Stable core ontology relationship types."""

    CONTAINS = "CONTAINS"
    REQUIRES = "REQUIRES"
    PRECEDES = "PRECEDES"
    HAS_PROCEDURE = "HAS_PROCEDURE"
    HAS_STEP = "HAS_STEP"
    HAS_ACTION = "HAS_ACTION"
    HAS_PRECONDITION = "HAS_PRECONDITION"
    HAS_POSTCONDITION = "HAS_POSTCONDITION"
    HAS_EXPECTED_STATE = "HAS_EXPECTED_STATE"
    HAS_SUCCESS_CRITERION = "HAS_SUCCESS_CRITERION"
    USES = "USES"
    ACTS_ON = "ACTS_ON"
    PRODUCES = "PRODUCES"
    HAS_MISTAKE = "HAS_MISTAKE"
    CORRECTED_BY = "CORRECTED_BY"
    HAS_ALTERNATIVE = "HAS_ALTERNATIVE"
    HAS_CONSTRAINT = "HAS_CONSTRAINT"
    ASSESSED_BY = "ASSESSED_BY"
    DEMONSTRATED_BY = "DEMONSTRATED_BY"
    SUPPORTED_BY = "SUPPORTED_BY"
    EXPLAINED_BY = "EXPLAINED_BY"
    RELATED_TO = "RELATED_TO"


class StatePhase(StrEnum):
    """Execution phase of an ExpectedState relative to a practical action."""

    PRE_ACTION = "PRE_ACTION"
    DURING_ACTION = "DURING_ACTION"
    POST_ACTION = "POST_ACTION"


class PrerequisiteType(StrEnum):
    """Category of a learning dependency edge."""

    CONCEPTUAL = "CONCEPTUAL"
    PRACTICAL = "PRACTICAL"
    ENVIRONMENTAL = "ENVIRONMENTAL"
    RECOMMENDED = "RECOMMENDED"


class ToleranceStatus(StrEnum):
    """Provenance status of quantitative acceptance tolerances."""

    SOURCE_STATED = "SOURCE_STATED"
    EXTERNALLY_VALIDATED = "EXTERNALLY_VALIDATED"
    REQUIRES_VALIDATION = "REQUIRES_VALIDATION"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ResolutionDecision(StrEnum):
    """Outcome of context-aware entity resolution."""

    MERGE = "MERGE"
    KEEP_SEPARATE = "KEEP_SEPARATE"
    CREATE_NEW = "CREATE_NEW"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class GraphValidationStatus(StrEnum):
    """Epistemic status of graph entities and relationships."""

    SOURCE_SUPPORTED = "SOURCE_SUPPORTED"
    INFERRED_CANDIDATE = "INFERRED_CANDIDATE"
    SCHEMA_VALID = "SCHEMA_VALID"
    EMPIRICALLY_VALIDATED = "EMPIRICALLY_VALIDATED"
    UNRESOLVED_CONFLICT = "UNRESOLVED_CONFLICT"
