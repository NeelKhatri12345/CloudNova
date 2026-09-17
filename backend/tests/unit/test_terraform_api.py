"""API tests for Terraform foundation endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.terraform import _get_binding_service, _get_management_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.models.enums import (
    TerraformIndexStatus,
    TerraformManagementStatus,
    TerraformStateBackendType,
)
from app.schemas.terraform import (
    TerraformBindingListResponse,
    TerraformBindingResponse,
    TerraformIndexRefreshResponse,
    TerraformManagementStatusResponse,
)

_API = "/api/v1/terraform"


def _mock_user():
    user = MagicMock()
    user.id = 7
    user.is_active = True
    return user


def _binding_response():
    now = datetime.now(timezone.utc)
    return TerraformBindingResponse(
        id=1,
        aws_account_id=5,
        name="primary",
        is_enabled=True,
        repository_identifier="org/infra",
        default_branch="main",
        terraform_root_path="",
        state_backend_type=TerraformStateBackendType.S3,
        state_s3_bucket="tf-state",
        state_s3_key="prod/terraform.tfstate",
        state_s3_region="us-east-1",
        state_role_arn=None,
        workspace_name="prod",
        index_status=TerraformIndexStatus.IDLE,
        last_indexed_at=None,
        index_error=None,
        indexed_resource_count=0,
        github_connected=False,
        created_at=now,
        updated_at=now,
    )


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
    user = _mock_user()
    binding_svc = MagicMock()
    binding_svc.create_binding = AsyncMock(return_value=_binding_response())
    binding_svc.list_bindings = AsyncMock(
        return_value=TerraformBindingListResponse(
            bindings=[_binding_response()],
            total=1,
        )
    )
    binding_svc.get_binding = AsyncMock(return_value=_binding_response())
    binding_svc.update_binding = AsyncMock(return_value=_binding_response())

    mgmt_svc = MagicMock()
    mgmt_svc.refresh_binding_index = AsyncMock(
        return_value=TerraformIndexRefreshResponse(
            binding_id=1,
            index_status=TerraformIndexStatus.SUCCEEDED,
            indexed_resource_count=3,
            last_indexed_at=datetime.now(timezone.utc),
            index_error=None,
        )
    )
    mgmt_svc.get_management_status = AsyncMock(
        return_value=TerraformManagementStatusResponse(
            aws_account_id=5,
            resource_id="vol-0abc123",
            resource_type="ebs:volume",
            management_status=TerraformManagementStatus.TERRAFORM_MANAGED,
            terraform_address="module.storage.aws_ebs_volume.database",
        )
    )

    for p in _lifecycle_patches():
        p.start()
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_binding_service] = lambda: binding_svc
    app.dependency_overrides[_get_management_service] = lambda: mgmt_svc
    yield TestClient(app)
    app.dependency_overrides.clear()
    for p in _lifecycle_patches():
        p.stop()


def test_create_binding(client):
    resp = client.post(
        f"{_API}/bindings",
        json={
            "aws_account_id": 5,
            "name": "primary",
            "state_s3_bucket": "tf-state",
            "state_s3_key": "prod/terraform.tfstate",
            "state_s3_region": "us-east-1",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["github_connected"] is False


def test_list_bindings(client):
    resp = client.get(f"{_API}/bindings?account_id=5")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


def test_refresh_binding(client):
    resp = client.post(f"{_API}/bindings/1/refresh")
    assert resp.status_code == 200
    assert resp.json()["indexed_resource_count"] == 3


def test_management_status(client):
    resp = client.get(
        f"{_API}/management-status",
        params={
            "account_id": 5,
            "resource_id": "vol-0abc123",
            "resource_type": "ebs:volume",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["management_status"] == "terraform_managed"


def test_requires_auth():
    patches = _lifecycle_patches()
    for p in patches:
        p.start()
    try:
        app.dependency_overrides.clear()
        with TestClient(app) as unauth_client:
            resp = unauth_client.get(f"{_API}/bindings?account_id=5")
            assert resp.status_code in (401, 403)
    finally:
        app.dependency_overrides.clear()
        for p in patches:
            p.stop()
