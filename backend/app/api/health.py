"""Health and readiness API endpoints for Module 1."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from backend.app.core.config import AppSettings
from backend.app.core.dependencies import get_app_settings
from backend.app.providers.factory import ProviderRegistry
from backend.app.schemas.health import DependencyStatus, HealthResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse, summary="Liveness check")
async def get_health_status(
    settings: AppSettings = Depends(get_app_settings),
) -> HealthResponse:
    """
    Input:
        settings (AppSettings):
            Injected validated application settings.

    Processing:
        1. Construct a HealthResponse with status='ok', app_name, version, and environment.

    Output:
        HealthResponse:
            Liveness status payload for the running FastAPI service.

    Edge Cases Considered:
        - Does not expose any sensitive settings or API keys.
    """
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Readiness check")
async def check_readiness(
    request: Request,
    response: Response,
    settings: AppSettings = Depends(get_app_settings),
) -> ReadinessResponse:
    """
    Input:
        request (Request):
            Incoming FastAPI HTTP request used to inspect `app.state`.
        response (Response):
            FastAPI response object for setting HTTP 503 when not ready.
        settings (AppSettings):
            Injected validated application settings.

    Processing:
        1. Verify that validated AppSettings is available.
        2. Verify that ProviderRegistry is initialized on `request.app.state`.
        3. Record DependencyStatus entries only for Module 1 required dependencies.
        4. Set HTTP status to 503 if any required dependency is not ready.

    Output:
        ReadinessResponse:
            Readiness report listing Module 1 dependencies and provider mode.

    Edge Cases Considered:
        - Does not claim unconfigured future services (PostgreSQL, Neo4j, Redis) are healthy.
        - Returns HTTP 503 Service Unavailable if provider initialization failed or was skipped.
    """
    registry = getattr(request.app.state, "providers", None)
    providers_ready = isinstance(registry, ProviderRegistry)

    dependencies = [
        DependencyStatus(
            name="configuration",
            ready=True,
            detail=f"Validated for environment '{settings.environment}'.",
        ),
        DependencyStatus(
            name="provider_registry",
            ready=providers_ready,
            detail=(
                f"Initialized in '{registry.provider_mode}' mode."
                if providers_ready
                else "Provider registry is not initialized."
            ),
        ),
    ]

    all_ready = all(dep.ready for dep in dependencies)
    if not all_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if all_ready else "not_ready",
        app_name=settings.app_name,
        environment=settings.environment,
        provider_mode=registry.provider_mode if providers_ready else "uninitialized",
        dependencies=dependencies,
    )
