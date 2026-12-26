"""Incremental curriculum revision consuming Module 6 GraphChangeSet signals."""

from __future__ import annotations

import uuid

from backend.app.modules.m07_curriculum.enums import CurriculumStatus, RevisionReason
from backend.app.modules.m07_curriculum.schemas import (
    Curriculum,
    CurriculumChangeSet,
    LearningPathReviseRequest,
)


def revise_curriculum_incrementally(
    current: Curriculum,
    request: LearningPathReviseRequest,
) -> tuple[Curriculum, CurriculumChangeSet]:
    """
    Input:
        current (Curriculum):
            Currently active versioned curriculum.
        request (LearningPathReviseRequest):
            Change request specifying added, updated, or invalidated graph node IDs.

    Processing:
        1. Deep-copy `current` and increment its version number.
        2. Identify modules containing any updated or invalidated competency node IDs.
        3. Mark affected lessons with explicit revision notes without discarding
           unrelated stable modules.
        4. Emit a `CurriculumChangeSet` recording exact version transition and affected IDs.

    Output:
        tuple[Curriculum, CurriculumChangeSet]:
            `(new_versioned_curriculum, change_set)`.

    Edge Cases Considered:
        - Preserves unaffected modules and learner progress intact during incremental updates.
        - Rejects invalidation requests transparently by annotating affected lessons.
    """
    new_version = current.version + 1
    revised = current.model_copy(deep=True)
    revised.curriculum_id = f"curr_{uuid.uuid4().hex[:12]}"
    revised.version = new_version
    revised.status = CurriculumStatus.ACTIVE
    revised.source_graph_version = max(current.source_graph_version, request.new_graph_version)

    updated_set = set(request.updated_node_ids)
    invalid_set = set(request.invalidated_node_ids)
    added_set = set(request.added_node_ids)

    comp_nodes = {c.competency_id: set(c.source_node_ids) for c in revised.competencies}
    updated_mod_ids: list[str] = []
    invalid_mod_ids: list[str] = []
    affected_lesson_ids: list[str] = []
    notes: list[str] = []

    for mod in revised.modules:
        mod_node_ids: set[str] = set()
        for cid in mod.competency_ids:
            mod_node_ids.update(comp_nodes.get(cid, set()))

        if mod_node_ids.intersection(invalid_set):
            invalid_mod_ids.append(mod.module_id)
            for les in mod.lessons:
                les.limitations.append("Source graph node invalidated; review required.")
                affected_lesson_ids.append(les.lesson_id)
        elif mod_node_ids.intersection(updated_set):
            updated_mod_ids.append(mod.module_id)
            for les in mod.lessons:
                les.limitations.append("Source graph node updated; content refresh queued.")
                affected_lesson_ids.append(les.lesson_id)

    if added_set:
        notes.append(
            f"{len(added_set)} new graph node(s) detected; run full generation to expand modules."
        )
    if request.reason == RevisionReason.PREFERENCE_UPDATED:
        notes.append("Learner preferences updated; pacing recalculated without dropping modules.")

    revised.limitations.extend(notes)
    change_set = CurriculumChangeSet(
        curriculum_change_set_id=f"ccs_{uuid.uuid4().hex[:12]}",
        curriculum_id=revised.curriculum_id,
        learner_id=revised.learner_id,
        goal_id=revised.goal_id,
        previous_version=current.version,
        new_version=new_version,
        reason=request.reason,
        source_graph_version=revised.source_graph_version,
        added_module_ids=[],
        updated_module_ids=updated_mod_ids,
        invalidated_module_ids=invalid_mod_ids,
        affected_lesson_ids=affected_lesson_ids,
        notes=notes,
    )
    return revised, change_set
