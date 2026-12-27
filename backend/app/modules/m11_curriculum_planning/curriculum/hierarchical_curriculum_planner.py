"""Dynamic hierarchical module grouping driven by prerequisite depth and scope."""

from __future__ import annotations

from backend.app.modules.m11_curriculum_planning.schemas import (
    CurriculumModuleSpec,
    DiscoveredCompetency,
    LessonSpec,
)


def compute_prerequisite_depths(
    competencies: list[DiscoveredCompetency],
    ordered_ids: list[str],
) -> dict[str, int]:
    """
    Input:
        competencies (list[DiscoveredCompetency]): Consolidated competencies.
        ordered_ids (list[str]): Topologically ordered competency IDs.

    Processing:
        1. Assign depth `0` to root competencies with no prerequisites.
        2. Assign `1 + max(depth[prereq])` for downstream competencies.

    Output:
        dict[str, int]: Mapping `competency_id -> prerequisite_depth`.

    Edge Cases Considered:
        - Missing prerequisite IDs are ignored safely.
    """
    comp_map = {c.competency_id: c for c in competencies}
    depths: dict[str, int] = {}
    for cid in ordered_ids or [c.competency_id for c in competencies]:
        comp = comp_map.get(cid)
        if comp is None:
            continue
        p_depths = [depths[p] for p in comp.prerequisite_ids if p in depths]
        depths[cid] = (max(p_depths) + 1) if p_depths else 0
    return depths


def group_lessons_hierarchically(
    target_skill: str,
    competencies: list[DiscoveredCompetency],
    ordered_ids: list[str],
    lessons_by_comp: dict[str, LessonSpec],
) -> list[CurriculumModuleSpec]:
    """
    Input:
        target_skill (str): Skill title.
        competencies (list[DiscoveredCompetency]): Consolidated competencies.
        ordered_ids (list[str]): Validated topological order.
        lessons_by_comp (dict[str, LessonSpec]): Prebuilt lessons keyed by competency ID.

    Processing:
        1. For narrow goals (<= 3 competencies and max depth <= 1), emit 1 focused module.
        2. For broader goals (>= 4 competencies or depth >= 2), partition naturally into
           learning phases (`foundations` -> `core_practice` -> `applied_mastery`) based on
           prerequisite depth + difficulty tier — never artificially padding module count.

    Output:
        list[CurriculumModuleSpec]: Ordered hierarchical modules with `learning_phase`.

    Edge Cases Considered:
        - Empty lesson maps return an empty list safely.
    """
    seq = [cid for cid in (ordered_ids or list(lessons_by_comp.keys())) if cid in lessons_by_comp]
    if not seq:
        return []

    depths = compute_prerequisite_depths(competencies, seq)
    max_depth = max(depths.values()) if depths else 0
    comp_map = {c.competency_id: c for c in competencies}

    if len(seq) <= 3 and max_depth <= 1:
        return [
            CurriculumModuleSpec(
                module_id="mod_1",
                title=f"{target_skill.title()} — Foundations",
                objective=f"Master core foundational competencies for {target_skill}.",
                learning_phase="foundations",
                lessons=[lessons_by_comp[cid] for cid in seq],
            )
        ]

    buckets: dict[str, list[LessonSpec]] = {
        "foundations": [],
        "core_practice": [],
        "applied_mastery": [],
    }
    for cid in seq:
        d = depths.get(cid, 0)
        diff = comp_map[cid].difficulty_level.lower() if cid in comp_map else "beginner"
        if diff == "advanced" or d >= 2:
            buckets["applied_mastery"].append(lessons_by_comp[cid])
        elif d == 1 or diff == "intermediate":
            buckets["core_practice"].append(lessons_by_comp[cid])
        else:
            buckets["foundations"].append(lessons_by_comp[cid])

    titles = {
        "foundations": f"{target_skill.title()} — Phase 1: Foundations",
        "core_practice": f"{target_skill.title()} — Phase 2: Core Practice",
        "applied_mastery": f"{target_skill.title()} — Phase 3: Applied Mastery",
    }
    modules: list[CurriculumModuleSpec] = []
    for phase, lessons in buckets.items():
        if not lessons:
            continue
        modules.append(
            CurriculumModuleSpec(
                module_id=f"mod_{len(modules) + 1}",
                title=titles[phase],
                objective=f"Progress through {phase.replace('_', ' ')} for {target_skill}.",
                learning_phase=phase,
                lessons=lessons,
            )
        )
    return modules
