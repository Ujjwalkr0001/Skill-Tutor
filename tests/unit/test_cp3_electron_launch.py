"""The API must not try to launch a desktop app inside the server process."""

from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from backend.app.modules.m12_checkpoint3.router import launch_electron_companion


def test_server_rejects_desktop_launch() -> None:
    with pytest.raises(HTTPException) as exc:
        asyncio.run(launch_electron_companion())

    assert exc.value.status_code == 409
    assert "learner's device" in exc.value.detail
