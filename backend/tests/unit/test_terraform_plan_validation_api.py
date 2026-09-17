"""API tests for Terraform plan validation."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.terraform import _get_plan_validation_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.terraform import TerraformPlanValidationResult

_API = "/api/v1/terraform/plan-validation"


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
    now = datetime.now(timezone.utc)
    svc.validate_plan = AsyncMock(
        return_value=TerraformPlanValidationResult(
            success=True,
            safe=True,
            status="safe",
            rule_id="ebs_gp2_to_gp3",
            aws_resource_id="vol-0abc123",
            resource_type="ebs:volume",
            terraform_address="aws_ebs_volume.example",
            init_succeeded=True,
            plan_succeeded=True,
            validation_succeeded=True,
            generated_at=now,
        )
    )

    for p in _lifecycle_patches():
        p.start()
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_plan_validation_service] = lambda: svc
    yield TestClient(app)
    app.dependency_overrides.clear()
    for p in _lifecycle_patches():
        p.stop()


def test_plan_validation_requires_auth():
    for p in _lifecycle_patches():
        p.start()
    try:
        resp = TestClient(app).post(
            _API,
            json={
                "aws_account_id": 5,
                "resource_id": "vol-0abc123",
                "resource_type": "ebs:volume",
            },
        )
        assert resp.status_code in (401, 403)
    finally:
        for p in _lifecycle_patches():
            p.stop()


def test_plan_validation_endpoint(client):
    resp = client.post(
        _API,
        json={
            "aws_account_id": 5,
            "resource_id": "vol-0abc123",
            "resource_type": "ebs:volume",
            "rule_id": "ebs_gp2_to_gp3",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["safe"] is True
    assert body["status"] == "safe"
    assert "patched_file" not in body
    assert "stdout" not in body
