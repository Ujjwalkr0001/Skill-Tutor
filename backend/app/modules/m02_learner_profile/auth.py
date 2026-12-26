"""Authentication, Argon2id password hashing, JWT tokens, and ownership guards."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.database import get_database_session
from backend.app.core.dependencies import get_app_settings
from backend.app.core.exceptions import ForbiddenError, UnauthorizedError
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m02_learner_profile.repository import LearnerRepository

_password_hasher = PasswordHasher()
_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """
    Input:
        plain_password (str):
            Raw plaintext password supplied during learner registration.

    Processing:
        1. Hash the password using Argon2id via `argon2-cffi`.

    Output:
        str:
            Encoded Argon2id password hash safe for persistent storage.

    Edge Cases Considered:
        - Uses maintained Argon2id library rather than custom cryptographic algorithms.
    """
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """
    Input:
        plain_password (str):
            Plaintext password supplied during login.
        password_hash (str):
            Stored Argon2id password hash from the database.

    Processing:
        1. Verify `plain_password` against `password_hash` with `PasswordHasher.verify()`.
        2. Return True on match, False on mismatch or malformed hash.

    Output:
        bool:
            True if the password matches the stored hash, False otherwise.

    Edge Cases Considered:
        - Handles invalid or corrupted stored hashes cleanly by returning False.
    """
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(learner_id: uuid.UUID, settings: AppSettings) -> tuple[str, int]:
    """
    Input:
        learner_id (uuid.UUID):
            Authenticated learner's unique identifier.
        settings (AppSettings):
            Application settings providing JWT secret, algorithm, and expiry minutes.

    Processing:
        1. Compute expiration timestamp in UTC.
        2. Build minimal JWT payload containing `sub`, `iat`, and `exp`.
        3. Sign and encode the JWT using PyJWT.

    Output:
        tuple[str, int]:
            `(encoded_jwt_token, expires_in_seconds)`.

    Edge Cases Considered:
        - Includes only the learner UUID in `sub`; never embeds email or sensitive data.
    """
    expires_seconds = settings.access_token_expire_minutes * 60
    now = datetime.now(UTC)
    payload = {
        "sub": str(learner_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_seconds)).timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_seconds


def decode_access_token(token: str, settings: AppSettings) -> uuid.UUID:
    """
    Input:
        token (str):
            Bearer JWT token string supplied by the client.
        settings (AppSettings):
            Application settings providing JWT verification key and algorithm.

    Processing:
        1. Verify signature and expiration using PyJWT.
        2. Extract and parse the `sub` claim as a UUID.
        3. Raise UnauthorizedError on any invalid, expired, or malformed token.

    Output:
        uuid.UUID:
            Verified `learner_id` extracted from the token.

    Edge Cases Considered:
        - Rejects expired tokens, invalid signatures, missing `sub`, and non-UUID subjects.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
        )
        subject = payload.get("sub")
        if not subject:
            raise UnauthorizedError(message="Invalid authentication token.")
        return uuid.UUID(str(subject))
    except (jwt.PyJWTError, ValueError) as exc:
        raise UnauthorizedError(message="Invalid or expired authentication token.") from exc


async def authenticate_learner(
    repo: LearnerRepository,
    email: str,
    password: str,
) -> Learner:
    """
    Input:
        repo (LearnerRepository):
            Repository instance for loading the learner record.
        email (str):
            Email address provided during login.
        password (str):
            Plaintext password provided during login.

    Processing:
        1. Normalize email to lowercase and load the learner record.
        2. Verify learner exists, is active, and password matches stored Argon2id hash.
        3. Raise UnauthorizedError with a generic message on any failure.

    Output:
        Learner:
            Authenticated active Learner entity.

    Edge Cases Considered:
        - Returns the same generic error message for unknown email, inactive account,
          and wrong password to prevent account enumeration.
    """
    normalized_email = email.strip().lower()
    learner = await repo.get_learner_by_email(normalized_email)
    if learner is None or not learner.is_active:
        raise UnauthorizedError(message="Invalid email or password.")

    if not verify_password(password, learner.password_hash):
        raise UnauthorizedError(message="Invalid email or password.")

    return learner


async def get_current_learner(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> Learner:
    """
    Input:
        credentials (HTTPAuthorizationCredentials | None):
            Parsed Authorization Bearer token header.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Application settings containing JWT verification configuration.

    Processing:
        1. Require a non-empty Bearer token; otherwise raise UnauthorizedError.
        2. Decode and verify the token to obtain `learner_id`.
        3. Load the learner record and verify `is_active` is True.

    Output:
        Learner:
            Authenticated, active Learner entity for the current request.

    Edge Cases Considered:
        - Rejects missing header, invalid scheme, deactivated learners, and deleted learners.
    """
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError(message="Authentication credentials were not provided.")

    learner_id = decode_access_token(credentials.credentials, settings)
    repo = LearnerRepository(session)
    learner = await repo.get_learner_by_id(learner_id)
    if learner is None or not learner.is_active:
        raise UnauthorizedError(message="Authenticated learner account is unavailable.")

    return learner


def validate_resource_ownership(
    owner_learner_id: uuid.UUID,
    current_learner_id: uuid.UUID,
    resource_type: str = "resource",
) -> None:
    """
    Input:
        owner_learner_id (uuid.UUID):
            Learner ID stored on the target resource.
        current_learner_id (uuid.UUID):
            Authenticated learner ID from the verified token.
        resource_type (str):
            Human-readable resource category for error context.

    Processing:
        1. Compare `owner_learner_id` with `current_learner_id`.
        2. Raise ForbiddenError if they do not match.

    Output:
        None: Completes silently when ownership matches.

    Edge Cases Considered:
        - Never trusts a client-supplied `learner_id` as proof of identity.
    """
    if owner_learner_id != current_learner_id:
        raise ForbiddenError(
            message=f"You do not have permission to access this {resource_type}.",
            details={"resource_type": resource_type},
        )
