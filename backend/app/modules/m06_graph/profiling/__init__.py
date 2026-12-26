"""Context profiling and validated dynamic domain schema registry."""

from __future__ import annotations

import re
import uuid

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m05_knowledge.schemas import MultimodalKnowledgeUnit
from backend.app.modules.m06_graph.enums import CoreNodeType, GraphValidationStatus
from backend.app.modules.m06_graph.schemas import ContextProfile, SchemaExtension

_SAFE_TYPE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,63}$")


def build_context_profile(
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    target_skill: str,
    learning_objective: str,
    knowledge_units: list[MultimodalKnowledgeUnit],
    known_schema_types: list[str] | None = None,
) -> ContextProfile:
    """
    Input:
        learner_id (uuid.UUID):
            Owning learner identifier.
        goal_id (uuid.UUID):
            Target learning goal identifier.
        target_skill (str):
            Learner-specified skill name (e.g., `'Excel'`, `'Embroidery'`).
        learning_objective (str):
            Goal learning objective text.
        knowledge_units (list[MultimodalKnowledgeUnit]):
            Bounded set of Module 5 knowledge units for context extraction.
        known_schema_types (list[str] | None):
            Optional previously registered semantic subtypes.

    Processing:
        1. Infer high-level domain label from `target_skill` and available modalities.
        2. Collect distinct languages and modalities across `knowledge_units`.
        3. Extract bounded technical vocabulary keywords (top unique capitalized terms).

    Output:
        ContextProfile:
            Bounded domain context profile guiding extraction and entity resolution.

    Edge Cases Considered:
        - Works safely for unseen skills and empty knowledge unit lists.
    """
    skill_low = target_skill.strip().lower()
    digital_hints = ("excel", "powerpoint", "python", "sql", "word", "web", "code", "software")
    domain = "digital_skill" if any(h in skill_low for h in digital_hints) else "general_skill"

    modalities = sorted(
        {m for u in knowledge_units for m in u.verification_evidence_metadata.available_modalities}
    )
    languages = sorted({u.language for u in knowledge_units if u.language})
    vocab: list[str] = []
    for unit in knowledge_units[:50]:
        for word in re.findall(r"\b[A-Z][A-Za-z0-9_]{2,}\b", unit.normalized_text):
            if word not in vocab:
                vocab.append(word)
            if len(vocab) >= 40:
                break

    return ContextProfile(
        context_profile_id=f"ctx_{uuid.uuid4().hex[:12]}",
        learner_id=learner_id,
        goal_id=goal_id,
        target_skill=target_skill,
        domain=domain,
        learning_objective=learning_objective,
        resource_languages=languages,
        technical_vocabulary=vocab,
        available_modalities=modalities,
        known_schema_types=list(known_schema_types or []),
    )


class SchemaRegistry:
    """Versioned registry validating domain-specific semantic subtypes against core ontology."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize empty extensions dictionary and version counter.

        Output:
            None: Initializes SchemaRegistry.

        Edge Cases Considered:
            - Never mutates core ontology enum values.
        """
        self._extensions: dict[str, SchemaExtension] = {}
        self.version = 1

    def validate_and_register(self, extension: SchemaExtension) -> SchemaExtension:
        """
        Input:
            extension (SchemaExtension):
                Candidate domain-specific subtype proposed for a core ontology node.

        Processing:
            1. Reject unsafe or malformed type identifiers (must match `[A-Za-z][A-Za-z0-9_]+`).
            2. Reject duplicates with mismatched `parent_core_type`.
            3. Verify `parent_core_type` is a valid `CoreNodeType`.
            4. Mark as `SCHEMA_VALID`, store, and increment registry version.

        Output:
            SchemaExtension:
                Validated and registered schema extension.

        Edge Cases Considered:
            - Blocks injection-like names such as `Foo; DROP` or spaces.
            - Idempotent when registering the exact same subtype under the same parent.
        """
        if not _SAFE_TYPE_NAME.match(extension.name):
            raise ValidationError(
                message=f"Invalid schema extension name: '{extension.name}'.",
                details={"name": extension.name},
            )
        if not isinstance(extension.parent_core_type, CoreNodeType):
            raise ValidationError(message="Extension must reference a valid CoreNodeType.")

        existing = self._extensions.get(extension.name)
        if existing is not None:
            if existing.parent_core_type != extension.parent_core_type:
                raise ValidationError(
                    message=(
                        f"Schema extension '{extension.name}' already registered under "
                        f"'{existing.parent_core_type.value}'."
                    ),
                    details={"name": extension.name},
                )
            return existing

        validated = extension.model_copy(
            update={"validation_status": GraphValidationStatus.SCHEMA_VALID}
        )
        self._extensions[validated.name] = validated
        self.version += 1
        return validated

    def list_extensions(self) -> list[SchemaExtension]:
        """
        Input:
            None.

        Processing:
            1. Return all registered SchemaExtension records sorted by name.

        Output:
            list[SchemaExtension]:
                Registered domain schema extensions.

        Edge Cases Considered:
            - Returns empty list when no extensions have been added.
        """
        return [self._extensions[k] for k in sorted(self._extensions)]
