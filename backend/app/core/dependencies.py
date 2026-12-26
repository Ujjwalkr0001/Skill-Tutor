"""FastAPI dependency injection helpers for HunarVerse AI."""

from __future__ import annotations

from fastapi import Request

from backend.app.core.config import AppSettings, get_settings
from backend.app.core.exceptions import ConfigurationError
from backend.app.providers.factory import ProviderRegistry


def get_app_settings(request: Request) -> AppSettings:
    """
    Input:
        request (Request):
            Incoming FastAPI HTTP request object.

    Processing:
        1. Attempt to retrieve `settings` from `request.app.state`.
        2. Fall back to cached `get_settings()` if `app.state.settings` is not set.

    Output:
        AppSettings:
            Validated application settings for the active application.

    Edge Cases Considered:
        - Supports unit tests that construct requests without running lifespan.
    """
    settings = getattr(request.app.state, "settings", None)
    if isinstance(settings, AppSettings):
        return settings
    return get_settings()


def get_provider_registry(request: Request) -> ProviderRegistry:
    """
    Input:
        request (Request):
            Incoming FastAPI HTTP request object.

    Processing:
        1. Retrieve `providers` from `request.app.state`.
        2. Raise ConfigurationError if the provider registry was not initialized.

    Output:
        ProviderRegistry:
            Initialized AI provider registry attached to the application state.

    Edge Cases Considered:
        - Fails clearly with ConfigurationError instead of returning None if lifespan did not run.
    """
    registry = getattr(request.app.state, "providers", None)
    if not isinstance(registry, ProviderRegistry):
        raise ConfigurationError(
            message="Provider registry is not initialized.",
            details={"component": "provider_registry"},
        )
    return registry
