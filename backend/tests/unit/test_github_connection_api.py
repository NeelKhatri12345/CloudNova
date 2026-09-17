"""API tests for GitHub connection test endpoint."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.terraform import _get_github_connection_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.terraform import GitHubConnectionTestResponse

_API = "/api/v1/terraform/bindings/5/test-github-connection"


def _lifecycle_patches():
    return (
        patch("app.main.start_scheduler", new=AsyncMock()),
        patch("app.main.stop_scheduler", new=AsyncMock()),
        patch("app.main.start_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.stop_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.dispose_engine", new=AsyncMock()),
    )


@pytest.fixture()
def client():
    user = MagicMock()
    user.id = 7
    user.is_active = True
    svc = MagicMock()
    svc.test_connection = AsyncMock(
        return_value=GitHubConnectionTestResponse(
            accessible=True,
            repository_identifier="org/infra",
            default_branch="main",
            terraform_root_path="terraform",
            installation_id=99,
            file_count=3,
        )
    )
    for p in _lifecycle_patches():
        p.start()
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_github_connection_service] = lambda: svc
    yield TestClient(app)
    app.dependency_overrides.clear()
    for p in _lifecycle_patches():
        p.stop()


def test_github_connection_test_endpoint(client):
    resp = client.post(_API)
    assert resp.status_code == 200
    body = resp.json()
    assert body["accessible"] is True
    assert body["file_count"] == 3
    assert "token" not in body
    assert "private" not in json.dumps(body).lower()
