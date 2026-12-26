"""FastAPI router exposing Module 6 procedural knowledge graph build endpoint."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.database import get_database_session
from backend.app.core.dependencies import get_app_settings
from backend.app.core.exceptions import ResourceNotFoundError
from backend.app.modules.m02_learner_profile.auth import (
    get_current_learner,
    validate_resource_ownership,
)
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m05_knowledge.repository import KnowledgeRepository
from backend.app.modules.m06_graph.graph.graph_builder import build_procedural_graph_snapshot
from backend.app.modules.m06_graph.graph.neo4j_repository import (
    Neo4jGraphRepository,
    create_neo4j_driver,
)
from backend.app.modules.m06_graph.schemas import ProceduralGraphSnapshot

router = APIRouter(prefix="/api/v1/learners/me/goals", tags=["Procedural Graph"])


@router.post(
    "/{goal_id}/graph/build",
    response_model=ProceduralGraphSnapshot,
    summary="Build procedural knowledge graph and ExpectedStates from Module 5 knowledge",
)
async def build_goal_graph_endpoint(
    goal_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> ProceduralGraphSnapshot:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier owned by the authenticated learner.
        current_learner (Learner):
            Authenticated learner.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Application settings (optionally containing Neo4j Aura credentials).

    Processing:
        1. Load and authorize the learning goal.
        2. Fetch active Module 5 `MultimodalKnowledgeUnit`s for `(learner_id, goal_id)`.
        3. Construct validated `ProceduralGraphSnapshot` with `ExpectedState` and
           `ActionSpecification` contracts.
        4. If `NEO4J_URI`, `NEO4J_USERNAME`, and `NEO4J_PASSWORD` are configured,
           persist the snapshot to Neo4j via parameterized batch `UNWIND`.

    Output:
        ProceduralGraphSnapshot:
            Complete procedural graph snapshot and `GraphChangeSet`.

    Edge Cases Considered:
        - Returns 403 for cross-learner access and 404 for missing goals.
        - Works cleanly even before Neo4j credentials are supplied (returns validated
          snapshot without failing on missing optional graph backend).
    """
    l_repo = LearnerRepository(session)
    goal = await l_repo.get_learning_goal_by_id(goal_id)
    if goal is None:
        raise ResourceNotFoundError(
            message="Learning goal not found.",
            details={"goal_id": str(goal_id)},
        )
    validate_resource_ownership(goal.learner_id, current_learner.learner_id, "learning_goal")

    k_repo = KnowledgeRepository(session)
    units = await k_repo.list_active_units_for_goal(current_learner.learner_id, goal_id)
    snapshot = build_procedural_graph_snapshot(
        learner_id=current_learner.learner_id,
        goal_id=goal_id,
        target_skill=goal.skill_name,
        learning_objective=goal.learning_objective,
        knowledge_units=units,
    )

    if settings.neo4j_uri and settings.neo4j_username and settings.neo4j_password is not None:
        driver = create_neo4j_driver(settings)
        try:
            neo_repo = Neo4jGraphRepository(driver, database=settings.neo4j_database)
            await neo_repo.initialize_constraints()
            await neo_repo.persist_snapshot(snapshot)
        finally:
            await driver.close()
    else:
        snapshot.validation_warnings.append(
            "Neo4j credentials not configured; graph snapshot was not persisted to Neo4j."
        )

    return snapshot
