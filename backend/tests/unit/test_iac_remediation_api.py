"""API tests for IaC remediation runs."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.terraform import _get_iac_remediation_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.models.enums import IacRemediationRunStatus
from app.schemas.iac_remediation import IacRemediationRunResponse

_CREATE = "/api/v1/terraform/remediation-runs"
_LIST = "/api/v1/terraform/remediation-runs"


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
    now = datetime.now(timezone.utc)
    svc = MagicMock()
    svc.create_run = AsyncMock(
        return_value=IacRemediationRunResponse(
            id=1,
            created_at=now,
            updated_at=now,
            approval_request_id=10,
            aws_account_id=5,
            terraform_binding_id=3,
            initiated_by_user_id=7,
            status=IacRemediationRunStatus.GENERATING,
            rule_id="ebs_gp2_to_gp3",
            resource_id="vol-1",
            resource_type="ebs:volume",
            default_branch="main",
        )
    )
    for p in _lifecycle_patches():
        p.start()
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_iac_remediation_service] = lambda: svc
    yield TestClient(app)
    app.dependency_overrides.clear()
    for p in _lifecycle_patches():
        p.stop()


def test_create_remediation_run(client):
    resp = client.post(_CREATE, json={"approval_request_id": 10})
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "generating"
    assert "token" not in body


def test_create_requires_auth():
    for p in _lifecycle_patches():
        p.start()
    try:
        resp = TestClient(app).post(_CREATE, json={"approval_request_id": 10})
        assert resp.status_code in (401, 403)
    finally:
        for p in _lifecycle_patches():
            p.stop()
