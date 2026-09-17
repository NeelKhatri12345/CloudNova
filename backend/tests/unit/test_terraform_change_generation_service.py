"""Tests for Terraform change generation orchestration."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.enums import TerraformManagementStatus
from app.schemas.terraform import TerraformChangeGenerationRequest, TerraformManagementStatusResponse
from app.services.terraform.source_provider import TerraformSourceFile, TerraformSourceProvider
from app.services.terraform_change_generation_service import TerraformChangeGenerationService

_HCL = Path(__file__).resolve().parents[1] / "fixtures" / "terraform" / "hcl"
_ACCOUNT_ID = 5
_USER_ID = 7


class _StaticSourceProvider(TerraformSourceProvider):
    def __init__(self, files: list[TerraformSourceFile]) -> None:
        self._files = files

    async def load_terraform_root_files(self, binding) -> list[TerraformSourceFile]:
        return self._files


def _managed_status(**kwargs):
    defaults = {
        "aws_account_id": _ACCOUNT_ID,
        "resource_id": "vol-0abc123",
        "resource_type": "ebs:volume",
        "management_status": TerraformManagementStatus.TERRAFORM_MANAGED,
        "terraform_binding_id": 10,
        "terraform_address": "aws_ebs_volume.example",
        "terraform_resource_type": "aws_ebs_volume",
        "repository_identifier": "org/infra",
        "matches": [],
        "details": {},
    }
    defaults.update(kwargs)
    return TerraformManagementStatusResponse(**defaults)


@pytest.fixture
def service():
    session = MagicMock()
    provider = _StaticSourceProvider([
        TerraformSourceFile(
            relative_path="volume_gp2.tf",
            content=(_HCL / "volume_gp2.tf").read_text(encoding="utf-8"),
        )
    ])
    svc = TerraformChangeGenerationService(session, source_provider=provider)  # override
    svc.management_service = MagicMock()
    svc.binding_repo = MagicMock()
    return svc


class TestTerraformChangeGenerationService:
    @pytest.mark.asyncio
    async def test_generates_change_for_managed_resource(self, service):
        service.management_service.get_management_status = AsyncMock(
            return_value=_managed_status(),
        )
        binding = MagicMock()
        binding.is_enabled = True
        binding.repository_identifier = "org/infra"
        service.binding_repo.get_by_id = AsyncMock(return_value=binding)

        result = await service.generate_change(
            _USER_ID,
            TerraformChangeGenerationRequest(
                aws_account_id=_ACCOUNT_ID,
                resource_id="vol-0abc123",
                resource_type="ebs:volume",
                rule_id="ebs_gp2_to_gp3",
            ),
        )
        assert result.success is True
        assert result.change_type == "attribute_update"
        assert result.original_value == "gp2"
        assert result.proposed_value == "gp3"
        assert result.terraform_address == "aws_ebs_volume.example"
        assert result.binding_id == 10
        assert "AKIA" not in (result.unified_diff or "")
        assert "password" not in (result.unified_diff or "")

    @pytest.mark.asyncio
    async def test_rejects_unknown_management(self, service):
        service.management_service.get_management_status = AsyncMock(
            return_value=_managed_status(
                management_status=TerraformManagementStatus.UNKNOWN,
                reason="terraform_index_not_refreshed",
                terraform_address=None,
                terraform_resource_type=None,
                terraform_binding_id=None,
            ),
        )
        result = await service.generate_change(
            _USER_ID,
            TerraformChangeGenerationRequest(
                aws_account_id=_ACCOUNT_ID,
                resource_id="vol-1",
                resource_type="ebs:volume",
            ),
        )
        assert result.success is False
        assert result.change_type == "unavailable"
        assert result.reason == "terraform_index_not_refreshed"

    @pytest.mark.asyncio
    async def test_rejects_unmanaged(self, service):
        service.management_service.get_management_status = AsyncMock(
            return_value=_managed_status(
                management_status=TerraformManagementStatus.TERRAFORM_UNMANAGED,
                reason="not_found_in_configured_terraform_state",
                terraform_address=None,
                terraform_binding_id=None,
            ),
        )
        result = await service.generate_change(
            _USER_ID,
            TerraformChangeGenerationRequest(
                aws_account_id=_ACCOUNT_ID,
                resource_id="vol-1",
                resource_type="ebs:volume",
            ),
        )
        assert result.success is False
        assert result.reason == "not_found_in_configured_terraform_state"

    @pytest.mark.asyncio
    async def test_rejects_wrong_terraform_resource_type(self, service):
        service.management_service.get_management_status = AsyncMock(
            return_value=_managed_status(
                terraform_resource_type="aws_instance",
                terraform_address="aws_instance.web",
            ),
        )
        binding = MagicMock(is_enabled=True, repository_identifier="org/infra")
        service.binding_repo.get_by_id = AsyncMock(return_value=binding)

        result = await service.generate_change(
            _USER_ID,
            TerraformChangeGenerationRequest(
                aws_account_id=_ACCOUNT_ID,
                resource_id="i-abc",
                resource_type="ebs:volume",
            ),
        )
        assert result.success is False
        assert result.reason == "wrong_terraform_resource_type"

    @pytest.mark.asyncio
    async def test_rejects_unsupported_rule(self, service):
        result = await service.generate_change(
            _USER_ID,
            TerraformChangeGenerationRequest(
                aws_account_id=_ACCOUNT_ID,
                resource_id="vol-1",
                resource_type="ebs:volume",
                rule_id="ec2_idle_underutilized",
            ),
        )
        assert result.success is False
        assert result.reason == "unsupported_rule"
