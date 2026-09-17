"""IacRemediationService unit tests."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.models.enums import ApprovalStatus, IacRemediationRunStatus, TerraformManagementStatus
from app.schemas.iac_remediation import IacRemediationRunCreateRequest
from app.schemas.terraform import TerraformManagementStatusResponse
from app.services.iac_remediation_service import IacRemediationService

_USER = 7
_ACCOUNT = 5
_APPROVAL_ID = 100


def _approval(**kwargs):
    defaults = {
        "id": _APPROVAL_ID,
        "aws_account_id": _ACCOUNT,
        "rule_id": "ebs_gp2_to_gp3",
        "resource_id": "vol-abc",
        "resource_type": "ebs:volume",
        "region": "us-east-1",
        "status": ApprovalStatus.APPROVED,
    }
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _mgmt(**kwargs):
    defaults = {
        "aws_account_id": _ACCOUNT,
        "resource_id": "vol-abc",
        "resource_type": "ebs:volume",
        "management_status": TerraformManagementStatus.TERRAFORM_MANAGED,
        "terraform_binding_id": 10,
        "terraform_address": "aws_ebs_volume.example",
        "terraform_resource_type": "aws_ebs_volume",
        "matches": [],
        "details": {},
    }
    defaults.update(kwargs)
    return TerraformManagementStatusResponse(**defaults)


def _run_row(**kwargs):
    now = datetime.now(timezone.utc)
    defaults = {
        "id": 1,
        "approval_request_id": _APPROVAL_ID,
        "aws_account_id": _ACCOUNT,
        "terraform_binding_id": 10,
        "initiated_by_user_id": _USER,
        "status": IacRemediationRunStatus.GENERATING,
        "rule_id": "ebs_gp2_to_gp3",
        "resource_id": "vol-abc",
        "resource_type": "ebs:volume",
        "terraform_address": "aws_ebs_volume.example",
        "terraform_resource_type": "aws_ebs_volume",
        "repository_identifier": "org/infra",
        "default_branch": "main",
        "remediation_branch": None,
        "pull_request_number": None,
        "pull_request_url": None,
        "commit_sha": None,
        "planned_commit_sha": None,
        "plan_summary": None,
        "plan_started_at": None,
        "plan_completed_at": None,
        "awaiting_merge_at": None,
        "merged_commit_sha": None,
        "applying_at": None,
        "apply_started_at": None,
        "apply_completed_at": None,
        "applied_commit_sha": None,
        "apply_summary": None,
        "error_code": None,
        "error_message": None,
        "created_at": now,
        "updated_at": now,
    }
    defaults.update(kwargs)
    return MagicMock(**defaults)


@pytest.fixture
def service():
    svc = IacRemediationService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.approval_repo = MagicMock()
    svc.binding_repo = MagicMock()
    svc.run_repo = MagicMock()
    svc.management_service = MagicMock()
    svc.audit_service = MagicMock()
    svc.audit_service.log = AsyncMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(is_active=True))
    return svc


@pytest.mark.asyncio
async def test_create_from_approved_approval(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval())
    service.run_repo.find_active_for_approval = AsyncMock(return_value=None)
    service.run_repo.find_active_for_resource = AsyncMock(return_value=None)
    service.management_service.get_management_status = AsyncMock(return_value=_mgmt())
    binding = MagicMock(
        id=10,
        is_enabled=True,
        aws_account_id=_ACCOUNT,
        repository_identifier="org/infra",
        default_branch="main",
    )
    service.binding_repo.get_by_id = AsyncMock(return_value=binding)
    service.run_repo.create = AsyncMock(return_value=_run_row())

    result = await service.create_run(
        _USER,
        IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID),
    )
    assert result.status == IacRemediationRunStatus.GENERATING
    service.run_repo.create.assert_awaited_once()
    create_payload = service.run_repo.create.await_args.args[0]
    assert "token" not in str(create_payload).lower()
    assert create_payload["terraform_binding_id"] == 10


@pytest.mark.asyncio
async def test_reject_unapproved(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval(status=ApprovalStatus.PENDING))
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_reject_rejected_approval(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval(status=ApprovalStatus.REJECTED))
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_reject_missing_approval(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=999))
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_reject_cross_account_approval(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval())
    service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_reject_disabled_binding(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval())
    service.run_repo.find_active_for_approval = AsyncMock(return_value=None)
    service.run_repo.find_active_for_resource = AsyncMock(return_value=None)
    service.management_service.get_management_status = AsyncMock(return_value=_mgmt())
    service.binding_repo.get_by_id = AsyncMock(return_value=MagicMock(is_enabled=False, aws_account_id=_ACCOUNT))
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_reject_unsupported_rule(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval(rule_id="other_rule"))
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_reject_not_managed(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval())
    service.run_repo.find_active_for_approval = AsyncMock(return_value=None)
    service.run_repo.find_active_for_resource = AsyncMock(return_value=None)
    service.management_service.get_management_status = AsyncMock(
        return_value=_mgmt(management_status=TerraformManagementStatus.UNKNOWN, terraform_binding_id=None),
    )
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_duplicate_active_run(service):
    service.approval_repo.get_by_id = AsyncMock(return_value=_approval())
    service.run_repo.find_active_for_approval = AsyncMock(return_value=_run_row())
    with pytest.raises(HTTPException) as exc:
        await service.create_run(_USER, IacRemediationRunCreateRequest(approval_request_id=_APPROVAL_ID))
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_transition_valid(service):
    service.run_repo.get_by_id = AsyncMock(return_value=_run_row())
    locked = _run_row()
    service.run_repo.get_by_id_locked = AsyncMock(return_value=locked)
    updated = _run_row(status=IacRemediationRunStatus.PR_CREATED)
    service.run_repo.update = AsyncMock(return_value=updated)
    result = await service.transition_run(
        _USER,
        1,
        IacRemediationRunStatus.PR_CREATED,
    )
    assert result.status == IacRemediationRunStatus.PR_CREATED


@pytest.mark.asyncio
async def test_transition_invalid(service):
    service.run_repo.get_by_id = AsyncMock(return_value=_run_row())
    service.run_repo.get_by_id_locked = AsyncMock(return_value=_run_row())
    with pytest.raises(ValueError):
        await service.transition_run(_USER, 1, IacRemediationRunStatus.PLAN_PASSED)


@pytest.mark.asyncio
async def test_get_run_isolation(service):
    service.run_repo.get_by_id = AsyncMock(return_value=_run_row())
    service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await service.get_run(_USER, 1)
    assert exc.value.status_code == 403
