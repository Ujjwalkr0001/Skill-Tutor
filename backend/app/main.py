"""FastAPI application factory, lifespan management, and middleware."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.health import router as health_router
from backend.app.core.config import AppSettings, get_settings, validate_configuration
from backend.app.core.database import (
    close_database_engine,
    create_database_engine,
    create_session_factory,
)
from backend.app.core.dependencies import get_app_settings
from backend.app.core.exceptions import (
    HunarVerseError,
    handle_application_exception,
    handle_unexpected_exception,
    register_exception_handlers,
)
from backend.app.core.logging import configure_logging, get_logger, set_request_id_context
from backend.app.modules.m02_learner_profile.router import router as learner_router
from backend.app.modules.m03_resources.router import router as resources_router
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m04_ingestion.router import router as ingestion_router
from backend.app.modules.m05_knowledge.router import router as knowledge_router
from backend.app.modules.m06_graph.router import router as graph_router
from backend.app.modules.m07_5_demo.router import router as demo_router
from backend.app.modules.m07_6_companion.router import router as companion_router
from backend.app.modules.m07_curriculum.router import router as curriculum_router
from backend.app.providers.factory import initialize_providers
from backend.app.schemas.common import RootInfoResponse

logger = get_logger("main")


def generate_request_id() -> str:
    """
    Input:
        None.

    Processing:
        1. Generate a random UUID4 identifier and return its hexadecimal string.

    Output:
        str:
            A 32-character lowercase hexadecimal request identifier.

    Edge Cases Considered:
        - Uses cryptographically random UUID4 to prevent collisions across concurrent requests.
    """
    return uuid.uuid4().hex


async def request_id_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """
    Input:
        request (Request):
            Incoming FastAPI HTTP request.
        call_next (Callable[[Request], Awaitable[Response]]):
            Next ASGI handler in the middleware chain.

    Processing:
        1. Read `X-Request-ID` header if provided and non-empty; otherwise call
           `generate_request_id()`.
        2. Store the request ID on `request.state.request_id` and in the logging ContextVar.
        3. Invoke `call_next(request)` to process the request.
        4. Attach `X-Request-ID` to the response headers and reset the ContextVar.

    Output:
        Response:
            HTTP response with the `X-Request-ID` header set.

    Edge Cases Considered:
        - Resets ContextVar in a finally block even if downstream handlers raise.
        - Ignores whitespace-only incoming `X-Request-ID` headers.
    """
    incoming_id = request.headers.get("X-Request-ID", "").strip()
    request_id = incoming_id if incoming_id else generate_request_id()
    request.state.request_id = request_id
    set_request_id_context(request_id)

    try:
        response = await call_next(request)
    except HunarVerseError as exc:
        response = await handle_application_exception(request, exc)
    except Exception as exc:
        response = await handle_unexpected_exception(request, exc)
    finally:
        set_request_id_context("-")

    response.headers["X-Request-ID"] = request_id
    return response


@asynccontextmanager
async def application_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Input:
        app (FastAPI):
            The FastAPI application instance entering its runtime lifecycle.

    Processing:
        1. Load or reuse validated AppSettings attached to `app.state`.
        2. Configure centralized logging with the configured log level.
        3. Initialize the AI provider registry via `initialize_providers(settings)`.
        4. Store settings and providers on `app.state` and log startup completion.
        5. Yield control to serve requests, then log shutdown on exit.

    Output:
        AsyncIterator[None]:
            Async context manager controlling startup and shutdown lifecycle.

    Edge Cases Considered:
        - Respects injected test settings on `app.state.settings` if already provided.
        - Logs startup metadata without exposing secrets or API keys.
    """
    existing_settings = getattr(app.state, "settings", None)
    settings = (
        validate_configuration(existing_settings)
        if isinstance(existing_settings, AppSettings)
        else get_settings()
    )

    configure_logging(settings.log_level)
    providers = initialize_providers(settings)

    app.state.settings = settings
    app.state.providers = providers
    app.state.storage = LocalStorageProvider(settings.storage_root_dir)

    db_engine = None
    if settings.database_url is not None:
        db_engine = create_database_engine(
            settings.database_url.get_secret_value(),
            echo=False,
        )
        app.state.db_engine = db_engine
        app.state.db_session_factory = create_session_factory(db_engine)
        logger.info("Database engine initialized.")
    else:
        app.state.db_engine = None
        app.state.db_session_factory = None

    logger.info(
        "Application started: name=%s version=%s env=%s provider_mode=%s",
        settings.app_name,
        settings.app_version,
        settings.environment,
        providers.provider_mode,
    )

    try:
        yield
    finally:
        if db_engine is not None:
            await close_database_engine(db_engine)
        logger.info("Application shutting down: name=%s", settings.app_name)


async def get_root_info(
    settings: AppSettings = Depends(get_app_settings),
) -> RootInfoResponse:
    """
    Input:
        settings (AppSettings):
            Injected validated application settings.

    Processing:
        1. Build and return RootInfoResponse containing public service metadata.

    Output:
        RootInfoResponse:
            Service name, version, environment, and status.

    Edge Cases Considered:
        - Exposes only public non-sensitive metadata.
    """
    return RootInfoResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        status="running",
    )


def create_application(settings: AppSettings | None = None) -> FastAPI:
    """
    Input:
        settings (AppSettings | None):
            Optional pre-built AppSettings for testing or custom configuration.

    Processing:
        1. Validate supplied settings or load default settings via `get_settings()`.
        2. Create the FastAPI instance with `application_lifespan`.
        3. Attach validated settings to `app.state.settings`.
        4. Register request ID middleware, exception handlers, root route, and health router.

    Output:
        FastAPI:
            Configured FastAPI application instance ready to serve requests.

    Edge Cases Considered:
        - Validates injected settings immediately so invalid configs fail fast.
    """
    resolved_settings = (
        validate_configuration(settings) if settings is not None else get_settings()
    )

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=application_lifespan,
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.middleware("http")(request_id_middleware)
    register_exception_handlers(app)

    app.add_api_route(
        "/",
        get_root_info,
        methods=["GET"],
        response_model=RootInfoResponse,
        tags=["Root"],
        summary="Service metadata",
    )
    app.include_router(health_router)
    app.include_router(learner_router)
    app.include_router(resources_router)
    app.include_router(ingestion_router)
    app.include_router(knowledge_router)
    app.include_router(graph_router)
    app.include_router(curriculum_router)
    app.include_router(demo_router)
    app.include_router(companion_router)

    return app


app = create_application()
