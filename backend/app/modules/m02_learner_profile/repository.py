"""Async SQLAlchemy repository for Module 2 learner profile persistence."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.m02_learner_profile.models import (
    ConsentPreferences,
    Learner,
    LearnerPreferences,
    LearningGoal,
)


class LearnerRepository:
    """Data-access layer encapsulating all SQL queries for Module 2."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session bound to the current request or transaction.

        Processing:
            1. Store the supplied AsyncSession reference on the repository instance.

        Output:
            None: Initializes LearnerRepository.

        Edge Cases Considered:
            - Does not commit inside the repository so services control transaction boundaries.
        """
        self._session = session

    async def get_learner_by_id(self, learner_id: uuid.UUID) -> Learner | None:
        """
        Input:
            learner_id (uuid.UUID):
                Unique identifier of the learner to retrieve.

        Processing:
            1. Execute a SELECT query on `learners` filtered by `learner_id`.
            2. Return the matching Learner row or None.

        Output:
            Learner | None:
                Matching Learner ORM instance or None if not found.

        Edge Cases Considered:
            - Returns None cleanly when no matching row exists.
        """
        stmt = select(Learner).where(Learner.learner_id == learner_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_learner_by_email(self, email: str) -> Learner | None:
        """
        Input:
            email (str):
                Normalized lowercase email address to look up.

        Processing:
            1. Execute a SELECT query on `learners` filtered by `email`.
            2. Return the matching Learner row or None.

        Output:
            Learner | None:
                Matching Learner ORM instance or None if not registered.

        Edge Cases Considered:
            - Assumes caller normalized email to lowercase before lookup.
        """
        stmt = select(Learner).where(Learner.email == email)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def persist_learner_bundle(
        self,
        learner: Learner,
        preferences: LearnerPreferences,
        consent: ConsentPreferences,
    ) -> Learner:
        """
        Input:
            learner (Learner):
                New Learner ORM entity.
            preferences (LearnerPreferences):
                Default LearnerPreferences entity linked to `learner`.
            consent (ConsentPreferences):
                Default ConsentPreferences entity linked to `learner`.

        Processing:
            1. Add learner, preferences, and consent objects to the active session.
            2. Flush pending inserts to surface constraint errors before commit.
            3. Commit the transaction atomically.
            4. Refresh and return the persisted Learner.

        Output:
            Learner:
                Persisted Learner entity with database-assigned timestamps.

        Edge Cases Considered:
            - Rolls back cleanly if any insert fails (e.g., duplicate email or partial error).
        """
        try:
            self._session.add(learner)
            self._session.add(preferences)
            self._session.add(consent)
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(learner)
            return learner
        except Exception:
            await self._session.rollback()
            raise

    async def get_preferences(self, learner_id: uuid.UUID) -> LearnerPreferences | None:
        """
        Input:
            learner_id (uuid.UUID):
                Unique identifier of the owning learner.

        Processing:
            1. Query `learner_preferences` by `learner_id`.
            2. Return the record or None if missing.

        Output:
            LearnerPreferences | None:
                Stored preferences entity or None.

        Edge Cases Considered:
            - Returns None if the learner has no preferences row.
        """
        stmt = select(LearnerPreferences).where(LearnerPreferences.learner_id == learner_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def persist_preferences(self, preferences: LearnerPreferences) -> LearnerPreferences:
        """
        Input:
            preferences (LearnerPreferences):
                Modified LearnerPreferences entity attached to the session.

        Processing:
            1. Flush and commit the updated preferences row.
            2. Refresh and return the persisted record.

        Output:
            LearnerPreferences:
                Persisted LearnerPreferences entity with updated timestamp.

        Edge Cases Considered:
            - Rolls back transaction if commit fails.
        """
        try:
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(preferences)
            return preferences
        except Exception:
            await self._session.rollback()
            raise

    async def persist_learning_goal(self, goal: LearningGoal) -> LearningGoal:
        """
        Input:
            goal (LearningGoal):
                New or updated LearningGoal ORM entity.

        Processing:
            1. Add the entity to the active session.
            2. Flush and commit the transaction.
            3. Refresh and return the persisted LearningGoal.

        Output:
            LearningGoal:
                Persisted LearningGoal entity.

        Edge Cases Considered:
            - Rolls back cleanly on any database write error.
        """
        try:
            self._session.add(goal)
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(goal)
            return goal
        except Exception:
            await self._session.rollback()
            raise

    async def get_learning_goal_by_id(self, goal_id: uuid.UUID) -> LearningGoal | None:
        """
        Input:
            goal_id (uuid.UUID):
                Unique identifier of the learning goal.

        Processing:
            1. Execute a SELECT query on `learning_goals` filtered by `goal_id`.
            2. Return the matching row or None.

        Output:
            LearningGoal | None:
                Matching LearningGoal ORM instance or None.

        Edge Cases Considered:
            - Ownership validation is intentionally performed in the service/auth layer
              so cross-learner access returns 403 Forbidden rather than leaking existence.
        """
        stmt = select(LearningGoal).where(LearningGoal.goal_id == goal_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_learning_goals_for_learner(
        self,
        learner_id: uuid.UUID,
    ) -> list[LearningGoal]:
        """
        Input:
            learner_id (uuid.UUID):
                Unique identifier of the owning learner.

        Processing:
            1. Query all `learning_goals` rows belonging to `learner_id`, ordered by
               priority ascending and created_at descending.
            2. Return the list of ORM entities.

        Output:
            list[LearningGoal]:
                All learning goals owned by the specified learner.

        Edge Cases Considered:
            - Returns an empty list if the learner has not created any goals yet.
        """
        stmt = (
            select(LearningGoal)
            .where(LearningGoal.learner_id == learner_id)
            .order_by(LearningGoal.priority.asc(), LearningGoal.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_consent(self, learner_id: uuid.UUID) -> ConsentPreferences | None:
        """
        Input:
            learner_id (uuid.UUID):
                Unique identifier of the owning learner.

        Processing:
            1. Query `consent_preferences` by `learner_id`.
            2. Return the entity or None.

        Output:
            ConsentPreferences | None:
                Stored consent preferences entity or None.

        Edge Cases Considered:
            - Returns None if no consent row exists for the learner.
        """
        stmt = select(ConsentPreferences).where(ConsentPreferences.learner_id == learner_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def persist_consent(self, consent: ConsentPreferences) -> ConsentPreferences:
        """
        Input:
            consent (ConsentPreferences):
                Modified ConsentPreferences entity.

        Processing:
            1. Flush and commit the updated consent record.
            2. Refresh and return the persisted entity.

        Output:
            ConsentPreferences:
                Persisted ConsentPreferences entity.

        Edge Cases Considered:
            - Rolls back cleanly if database persistence fails.
        """
        try:
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(consent)
            return consent
        except Exception:
            await self._session.rollback()
            raise

    async def deactivate_learner(self, learner: Learner) -> Learner:
        """
        Input:
            learner (Learner):
                Active Learner ORM entity to deactivate.

        Processing:
            1. Set `learner.is_active = False`.
            2. Flush and commit the update.
            3. Refresh and return the updated entity.

        Output:
            Learner:
                Deactivated Learner entity.

        Edge Cases Considered:
            - Uses soft deactivation so audit/future mastery deletion workflows remain explicit.
        """
        try:
            learner.is_active = False
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(learner)
            return learner
        except Exception:
            await self._session.rollback()
            raise

    async def hard_delete_learner(self, learner: Learner) -> None:
        """
        Input:
            learner (Learner):
                Learner ORM entity to permanently delete (cascades to preferences,
                consent, and learning goals).

        Processing:
            1. Delete `learner` from the session.
            2. Commit the transaction.

        Output:
            None: Removes the learner and cascaded Module 2 rows from the database.

        Edge Cases Considered:
            - Rolls back cleanly if the delete transaction fails.
        """
        try:
            await self._session.delete(learner)
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            raise
