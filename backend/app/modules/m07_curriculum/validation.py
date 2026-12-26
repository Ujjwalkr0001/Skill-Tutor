"""Structural, prerequisite, provenance, and feasibility validation for curricula."""

from __future__ import annotations

from backend.app.modules.m07_curriculum.schemas import Curriculum, CurriculumValidationReport


def validate_curriculum(curriculum: Curriculum) -> CurriculumValidationReport:
    """
    Input:
        curriculum (Curriculum):
            Generated or revised curriculum aggregate to verify.

    Processing:
        1. Confirm module sequence numbers are strictly positive and ordered.
        2. Verify all prerequisite module IDs refer to existing modules.
        3. Warn on lessons lacking source evidence IDs or tasks lacking ExpectedStates.
        4. Confirm total estimated minutes matches the sum of module durations.

    Output:
        CurriculumValidationReport:
            Validation status, hard errors, and advisory warnings.

    Edge Cases Considered:
        - Empty-module curriculum is flagged with a warning rather than silently approved.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not curriculum.modules:
        warnings.append("Curriculum contains zero modules; insufficient source knowledge.")

    module_ids = {m.module_id for m in curriculum.modules}
    computed_total = 0
    for expected_idx, mod in enumerate(curriculum.modules, start=1):
        if mod.sequence_order != expected_idx:
            errors.append(
                f"Module {mod.module_id} has sequence_order={mod.sequence_order}, "
                f"expected {expected_idx}."
            )
        for prereq_id in mod.prerequisite_module_ids:
            if prereq_id not in module_ids:
                errors.append(
                    f"Module {mod.module_id} references missing prerequisite {prereq_id}."
                )
        for lesson in mod.lessons:
            if not lesson.source_evidence_ids:
                warnings.append(f"Lesson {lesson.lesson_id} has no direct source_evidence_ids.")
            for task in lesson.tasks:
                if any(not s.verification_available for s in task.steps):
                    warnings.append(
                        f"Task {task.task_id} includes step(s) without ExpectedState verification."
                    )
        computed_total += mod.estimated_minutes

    if computed_total != curriculum.total_estimated_minutes:
        errors.append(
            f"total_estimated_minutes ({curriculum.total_estimated_minutes}) does not match "
            f"sum of module durations ({computed_total})."
        )

    return CurriculumValidationReport(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )
