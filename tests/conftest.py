"""Shared pytest fixtures for Module 1 tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from backend.app.core.config import AppSettings, get_settings
from backend.app.main import application_lifespan, create_application


@pytest.fixture(autouse=True)
def clear_settings_cache() -> Iterator[None]:
    """
    Input:
        None.

    Processing:
        1. Clear `get_settings` LRU cache before each test.
        2. Yield control to the test case.
        3. Clear `get_settings` LRU cache again after the test finishes.

    Output:
        Iterator[None]:
            Pytest generator fixture isolating cached settings across tests.

    Edge Cases Considered:
        - Prevents environment variable overrides in one test from leaking into another.
    """
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def mock_settings() -> AppSettings:
    """
    Input:
        None.

    Processing:
        1. Construct an AppSettings instance configured for offline test mock mode.

    Output:
        AppSettings:
            Validated test configuration in mock mode without external credentials.

    Edge Cases Considered:
        - Uses environment='test' and mock_mode=True so no API keys are required.
    """
    return AppSettings(
        _env_file=None,
        app_name="HunarVerse AI",
        app_version="0.1.0",
        environment="test",
        debug=True,
        ai_provider="mock",
        mock_mode=True,
        sarvam_api_key=None,
    )


@pytest.fixture()
async def async_client(mock_settings: AppSettings) -> AsyncIterator[httpx.AsyncClient]:
    """
    Input:
        mock_settings (AppSettings):
            Test application settings fixture.

    Processing:
        1. Build a FastAPI app using `create_application(mock_settings)`.
        2. Enter `application_lifespan(app)` so startup and shutdown hooks run.
        3. Yield an `httpx.AsyncClient` bound to `httpx.ASGITransport(app=app)`.

    Output:
        AsyncIterator[httpx.AsyncClient]:
            Configured async HTTP client executing directly against the FastAPI ASGI app.

    Edge Cases Considered:
        - Runs in-process without opening loopback sockets or triggering deprecation warnings.
    """
    app = create_application(mock_settings)
    transport = httpx.ASGITransport(app=app)
    async with (
        application_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield client
