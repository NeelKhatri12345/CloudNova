"""API tests for Terraform change generation."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.terraform import _get_change_generation_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.terraform import TerraformChangeResult

_API = "/api/v1/terraform/change-generation"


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
    svc.generate_change = AsyncMock(
        return_value=TerraformChangeResult(
            success=True,
            rule_id="ebs_gp2_to_gp3",
            aws_resource_id="vol-0abc123",
            resource_type="ebs:volume",
            change_type="attribute_update",
            changed_attributes=["type"],
            original_value="gp2",
            proposed_value="gp3",
            unified_diff="---\n+++",
            terraform_address="aws_ebs_volume.example",
            terraform_resource_type="aws_ebs_volume",
            binding_id=10,
            repository_identifier="org/infra",
            source_file_path="volume_gp2.tf",
            generated_at=now,
        )
    )

    for p in _lifecycle_patches():
        p.start()
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_change_generation_service] = lambda: svc
    yield TestClient(app)
    app.dependency_overrides.clear()
    for p in _lifecycle_patches():
        p.stop()


def test_change_generation_endpoint(client):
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
    assert body["success"] is True
    assert body["original_value"] == "gp2"
    assert body["proposed_value"] == "gp3"
    assert "state" not in body
    assert "token" not in body


def test_change_generation_requires_auth():
    patches = _lifecycle_patches()
    for p in patches:
        p.start()
    try:
        app.dependency_overrides.clear()
        with TestClient(app) as unauth_client:
            resp = unauth_client.post(
                _API,
                json={
                    "aws_account_id": 5,
                    "resource_id": "vol-1",
                    "resource_type": "ebs:volume",
                },
            )
            assert resp.status_code in (401, 403)
    finally:
        app.dependency_overrides.clear()
        for p in patches:
            p.stop()
