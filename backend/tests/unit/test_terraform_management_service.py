"""Tests for Terraform management detection and index refresh."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.enums import (
    TerraformIndexStatus,
    TerraformManagementStatus,
    TerraformStateBackendType,
)
from app.services.terraform_management_service import TerraformManagementService

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "terraform"
_ACCOUNT_ID = 5
_USER_ID = 7
_BINDING_ID = 10


def _account():
    account = MagicMock()
    account.id = _ACCOUNT_ID
    account.is_active = True
    account.role_arn = "arn:aws:iam::123456789012:role/CloudNova"
    return account


def _binding(**kwargs):
    defaults = dict(
        id=_BINDING_ID,
        aws_account_id=_ACCOUNT_ID,
        name="primary",
        is_enabled=True,
        state_backend_type=TerraformStateBackendType.S3,
        state_s3_bucket="tf-state",
        state_s3_key="prod/terraform.tfstate",
        state_s3_region="us-east-1",
        state_role_arn=None,
        workspace_name="prod",
        repository_identifier="org/infra",
        index_status=TerraformIndexStatus.IDLE,
        last_indexed_at=None,
        index_error=None,
        indexed_resource_count=0,
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _index_entry(**kwargs):
    defaults = dict(
        id=1,
        terraform_binding_id=_BINDING_ID,
        aws_account_id=_ACCOUNT_ID,
        terraform_resource_type="aws_ebs_volume",
        terraform_address="module.storage.aws_ebs_volume.database",
        aws_resource_id="vol-0abc123",
        cloud_resource_type="ebs:volume",
        region="us-east-1",
        workspace_name="prod",
        source="state",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


@pytest.fixture
def service():
    session = MagicMock()
    svc = TerraformManagementService(session)
    svc.accounts_repo = MagicMock()
    svc.binding_repo = MagicMock()
    svc.index_repo = MagicMock()
    svc.audit_service = MagicMock()
    svc.audit_service.log = AsyncMock()
    return svc


class TestManagementStatus:
    @pytest.mark.asyncio
    async def test_unknown_without_bindings(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.binding_repo.list_by_account_id = AsyncMock(return_value=[])
        result = await service.get_management_status(
            _USER_ID, _ACCOUNT_ID, "vol-1", "ebs:volume",
        )
        assert result.management_status == TerraformManagementStatus.UNKNOWN
        assert result.reason == "no_terraform_bindings_configured"

    @pytest.mark.asyncio
    async def test_terraform_managed_single_match(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.binding_repo.list_by_account_id = AsyncMock(return_value=[_binding()])
        entry = _index_entry()
        service.index_repo.find_by_resource = AsyncMock(return_value=[entry])
        service.binding_repo.get_by_id = AsyncMock(return_value=_binding())
        result = await service.get_management_status(
            _USER_ID, _ACCOUNT_ID, "vol-0abc123", "ebs:volume",
        )
        assert result.management_status == TerraformManagementStatus.TERRAFORM_MANAGED
        assert result.terraform_address == "module.storage.aws_ebs_volume.database"

    @pytest.mark.asyncio
    async def test_unknown_multiple_matches(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.binding_repo.list_by_account_id = AsyncMock(return_value=[_binding()])
        service.index_repo.find_by_resource = AsyncMock(return_value=[
            _index_entry(terraform_binding_id=10, terraform_address="a"),
            _index_entry(terraform_binding_id=11, terraform_address="b"),
        ])
        result = await service.get_management_status(
            _USER_ID, _ACCOUNT_ID, "vol-0abc123", "ebs:volume",
        )
        assert result.management_status == TerraformManagementStatus.UNKNOWN
        assert result.reason == "multiple_terraform_state_matches"

    @pytest.mark.asyncio
    async def test_unknown_when_index_not_refreshed(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.binding_repo.list_by_account_id = AsyncMock(return_value=[_binding()])
        service.index_repo.find_by_resource = AsyncMock(return_value=[])
        result = await service.get_management_status(
            _USER_ID, _ACCOUNT_ID, "vol-missing", "ebs:volume",
        )
        assert result.management_status == TerraformManagementStatus.UNKNOWN
        assert result.reason == "terraform_index_not_refreshed"

    @pytest.mark.asyncio
    async def test_unmanaged_after_successful_refresh(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.binding_repo.list_by_account_id = AsyncMock(return_value=[
            _binding(
                index_status=TerraformIndexStatus.SUCCEEDED,
                last_indexed_at=datetime.now(timezone.utc),
            )
        ])
        service.index_repo.find_by_resource = AsyncMock(return_value=[])
        result = await service.get_management_status(
            _USER_ID, _ACCOUNT_ID, "vol-missing", "ebs:volume",
        )
        assert result.management_status == TerraformManagementStatus.TERRAFORM_UNMANAGED
        assert result.reason == "not_found_in_configured_terraform_state"

    @pytest.mark.asyncio
    async def test_unauthorized_account(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
        with pytest.raises(HTTPException) as exc:
            await service.get_management_status(
                _USER_ID, _ACCOUNT_ID, "vol-1", "ebs:volume",
            )
        assert exc.value.status_code == 404


class TestIndexRefresh:
    @pytest.mark.asyncio
    async def test_refresh_rebuilds_index(self, service):
        state = json.loads((_FIXTURES / "state_v4_ebs_module.json").read_text())
        binding = _binding()
        service.binding_repo.get_by_id = AsyncMock(return_value=binding)
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.accounts_repo.get_by_id = AsyncMock(return_value=_account())
        service.binding_repo.update = AsyncMock(side_effect=lambda _id, data: MagicMock(
            id=_BINDING_ID,
            index_status=data.get("index_status", TerraformIndexStatus.SUCCEEDED),
            indexed_resource_count=data.get("indexed_resource_count", 1),
            last_indexed_at=data.get("last_indexed_at"),
            index_error=data.get("index_error"),
        ))
        service.index_repo.delete_by_binding_id = AsyncMock()
        service.index_repo.bulk_create = AsyncMock(return_value=1)

        with patch(
            "app.services.terraform_management_service.read_s3_terraform_state",
            new=AsyncMock(return_value=state),
        ):
            result = await service.refresh_binding_index(_USER_ID, _BINDING_ID)

        assert result.index_status == TerraformIndexStatus.SUCCEEDED
        assert result.indexed_resource_count == 1
        service.index_repo.delete_by_binding_id.assert_awaited_once_with(_BINDING_ID)
        service.index_repo.bulk_create.assert_awaited_once()
        rows = service.index_repo.bulk_create.await_args.args[0]
        assert rows[0]["aws_resource_id"] == "vol-0abc123"
        assert "password" not in rows[0]
        assert rows[0]["terraform_address"] == "module.storage.aws_ebs_volume.database"

    @pytest.mark.asyncio
    async def test_refresh_failure_does_not_persist_state(self, service):
        binding = _binding()
        service.binding_repo.get_by_id = AsyncMock(return_value=binding)
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_account())
        service.accounts_repo.get_by_id = AsyncMock(return_value=_account())
        service.binding_repo.update = AsyncMock(side_effect=lambda _id, data: MagicMock(
            id=_BINDING_ID,
            index_status=data.get("index_status", TerraformIndexStatus.FAILED),
            indexed_resource_count=0,
            last_indexed_at=None,
            index_error=data.get("index_error"),
        ))

        with patch(
            "app.services.terraform_management_service.read_s3_terraform_state",
            new=AsyncMock(side_effect=Exception("access denied")),
        ):
            with pytest.raises(HTTPException):
                await service.refresh_binding_index(_USER_ID, _BINDING_ID)

        service.index_repo.bulk_create.assert_not_called()
