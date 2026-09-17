"""Tests for Terraform plan validation orchestration."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.terraform import TerraformChangeResult, TerraformPlanValidationRequest
from app.services.terraform.terraform_cli import TerraformCliRunner, TerraformCommandResult
from app.services.terraform_plan_validation_service import TerraformPlanValidationService

_NOW = datetime.now(timezone.utc)
_HCL = Path(__file__).resolve().parents[1] / "fixtures" / "terraform" / "hcl"


def _change_result(**kwargs):
    defaults = {
        "success": True,
        "rule_id": "ebs_gp2_to_gp3",
        "aws_resource_id": "vol-0abc123",
        "resource_type": "ebs:volume",
        "change_type": "attribute_update",
        "changed_attributes": ["type"],
        "original_value": "gp2",
        "proposed_value": "gp3",
        "terraform_address": "aws_ebs_volume.example",
        "terraform_resource_type": "aws_ebs_volume",
        "binding_id": 10,
        "source_file_path": "volume_gp2.tf",
        "patched_file_relative_path": "volume_gp2.tf",
        "patched_file_content": (_HCL / "volume_gp3.tf").read_text(encoding="utf-8"),
        "generated_at": _NOW,
    }
    defaults.update(kwargs)
    return TerraformChangeResult(**defaults)


@pytest.fixture
def session():
    return MagicMock()


@pytest.fixture
def change_service():
    svc = MagicMock()
    svc.generate_change = AsyncMock(return_value=_change_result())
    provider = MagicMock()
    provider.load_tf_files = AsyncMock(
        return_value=[
            MagicMock(
                relative_path="volume_gp2.tf",
                content=(_HCL / "volume_gp2.tf").read_text(encoding="utf-8"),
            )
        ]
    )
    svc._source_provider_override = provider
    return svc


def _mock_cli_runner(plan_json: dict) -> TerraformCliRunner:
    runner = MagicMock(spec=TerraformCliRunner)
    runner.is_available.return_value = True
    runner.read_version.return_value = "1.5.0"
    runner.init.return_value = TerraformCommandResult(success=True, exit_code=0)
    runner.plan.return_value = TerraformCommandResult(success=True, exit_code=0)
    runner.show_json.return_value = TerraformCommandResult(
        success=True,
        exit_code=0,
        stdout_json=plan_json,
    )
    return runner


@pytest.mark.asyncio
async def test_no_op_skips_terraform(session, change_service):
    change_service.generate_change = AsyncMock(
        return_value=_change_result(success=True, change_type="no_op", reason="already_gp3"),
    )
    svc = TerraformPlanValidationService(session, change_service=change_service)
    svc.account_repo = MagicMock()
    svc.account_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(role_arn=None))

    result = await svc.validate_plan(
        7,
        TerraformPlanValidationRequest(
            aws_account_id=5,
            resource_id="vol-0abc123",
            resource_type="ebs:volume",
        ),
    )
    assert result.status == "no_op"
    assert result.plan_succeeded is False


@pytest.mark.asyncio
async def test_generation_failure_prevents_terraform(session, change_service):
    change_service.generate_change = AsyncMock(
        return_value=_change_result(success=False, change_type="rejected", reason="unsupported_rule"),
    )
    runner = _mock_cli_runner({})
    svc = TerraformPlanValidationService(session, change_service=change_service, cli_runner=runner)
    svc.account_repo = MagicMock()
    svc.account_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(role_arn=None))

    result = await svc.validate_plan(
        7,
        TerraformPlanValidationRequest(
            aws_account_id=5,
            resource_id="vol-0abc123",
            resource_type="ebs:volume",
        ),
    )
    assert result.reason_code == "source_generation_failed"
    runner.init.assert_not_called()


@pytest.mark.asyncio
async def test_safe_plan_pipeline(session, change_service):
    plan_json = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2", "size": 8},
                    "after": {"type": "gp3", "size": 8},
                    "after_unknown": {},
                },
            }
        ]
    }
    runner = _mock_cli_runner(plan_json)
    svc = TerraformPlanValidationService(session, change_service=change_service, cli_runner=runner)
    svc.account_repo = MagicMock()
    svc.account_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(role_arn=None, default_region="us-east-1"))
    binding = MagicMock()
    binding.github_installation_id = None
    binding.repository_identifier = None
    svc.binding_repo = MagicMock()
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding)

    with patch(
        "app.services.terraform_plan_validation_service.build_terraform_aws_env",
        return_value={"PATH": "/usr/bin"},
    ):
        result = await svc.validate_plan(
            7,
            TerraformPlanValidationRequest(
                aws_account_id=5,
                resource_id="vol-0abc123",
                resource_type="ebs:volume",
            ),
        )

    assert result.status == "safe"
    assert result.safe is True
    assert result.init_succeeded is True
    assert result.plan_succeeded is True
    assert result.validation_succeeded is True
    runner.init.assert_called_once()
    assert "AWS_SECRET" not in str(result.model_dump())


@pytest.mark.asyncio
async def test_init_failure(session, change_service):
    runner = _mock_cli_runner({})
    runner.init.return_value = TerraformCommandResult(
        success=False,
        exit_code=1,
        reason_code="terraform_init_failed",
        message="init failed",
    )
    svc = TerraformPlanValidationService(session, change_service=change_service, cli_runner=runner)
    svc.account_repo = MagicMock()
    svc.account_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(role_arn=None))
    svc.binding_repo = MagicMock()
    binding = MagicMock()
    binding.github_installation_id = None
    binding.repository_identifier = None
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding)

    with patch(
        "app.services.terraform_plan_validation_service.build_terraform_aws_env",
        return_value={},
    ):
        result = await svc.validate_plan(
            7,
            TerraformPlanValidationRequest(
                aws_account_id=5,
                resource_id="vol-0abc123",
                resource_type="ebs:volume",
            ),
        )
    assert result.reason_code == "terraform_init_failed"


@pytest.mark.asyncio
async def test_terraform_binary_unavailable(session, change_service):
    runner = MagicMock(spec=TerraformCliRunner)
    runner.is_available.return_value = False
    svc = TerraformPlanValidationService(session, change_service=change_service, cli_runner=runner)
    svc.account_repo = MagicMock()
    svc.account_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock())
    svc.binding_repo = MagicMock()
    binding = MagicMock()
    binding.github_installation_id = None
    binding.repository_identifier = None
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding)

    result = await svc.validate_plan(
        7,
        TerraformPlanValidationRequest(
            aws_account_id=5,
            resource_id="vol-0abc123",
            resource_type="ebs:volume",
        ),
    )
    assert result.reason_code == "terraform_binary_unavailable"
