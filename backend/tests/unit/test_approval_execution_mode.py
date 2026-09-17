"""Phase 3D-2C — approval execution mode (Direct AWS vs Terraform IaC)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.approval_request import ApprovalRequest
from app.models.enums import ApprovalExecutionMode, ApprovalStatus, IacRemediationRunStatus
from app.schemas.approval import ApprovalRequestResponse
from app.schemas.iac_remediation import IacRemediationRunCreateRequest, IacRemediationRunResponse
from app.services.approval_service import ApprovalService, execute_approval_request_background

_USER = 7
_ACCOUNT = 42


def _make_req(**kwargs):
    defaults = dict(
        id=1,
        aws_account_id=_ACCOUNT,
        requester_id=_USER,
        approver_id=None,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-12345",
        resource_type="ebs:volume",
        region="us-east-1",
        estimated_savings=Decimal("12.50"),
        currency="USD",
        evidence={},
        status=ApprovalStatus.PENDING,
        execution_mode=ApprovalExecutionMode.DIRECT_AWS,
        rejection_reason=None,
        execution_result=None,
        approved_at=None,
        rejected_at=None,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _make_service(*, req=None):
    svc = ApprovalService.__new__(ApprovalService)
    svc.session = MagicMock()
    svc.repository = MagicMock()
    svc.audit_service = MagicMock()
    svc.audit_service.log = AsyncMock()

    req = req or _make_req()
    account = MagicMock(user_id=_USER, is_active=True)

    async def _owned(account_id, user_id):
        if account_id == _ACCOUNT and user_id == _USER:
            return account
        raise ValueError("AWS account not found or access denied")

    svc._get_owned_account = AsyncMock(side_effect=_owned)

    lock_state = {"status": req.status}

    async def _locked(_id):
        return _make_req(status=lock_state["status"], execution_mode=req.execution_mode)

    async def _update(_id, data):
        lock_state.update(data)
        for k, v in data.items():
            setattr(req, k, v)
        return req

    svc.repository.get_by_id_locked = AsyncMock(side_effect=_locked)
    svc.repository.update = AsyncMock(side_effect=_update)
    svc.repository.get_by_id = AsyncMock(return_value=req)

    async def _owned_req(request_id, user_id, locked=False):
        if user_id != _USER:
            raise ValueError("Access denied to this approval request")
        return req

    svc._get_request_owned_by = AsyncMock(side_effect=_owned_req)
    return svc, req


def _execution_mode_type_processors():
    from sqlalchemy.dialects import postgresql

    col_type = ApprovalRequest.__table__.c.execution_mode.type
    dialect = postgresql.dialect()
    return col_type.result_processor(dialect, None), col_type.bind_processor(dialect)


def test_execution_mode_column_loads_existing_direct_aws_row():
    """Regression: VARCHAR 'direct_aws' from migration 0015 must map to DIRECT_AWS."""
    result_processor, _ = _execution_mode_type_processors()
    assert result_processor("direct_aws") == ApprovalExecutionMode.DIRECT_AWS
    assert result_processor("terraform_iac") == ApprovalExecutionMode.TERRAFORM_IAC


def test_execution_mode_column_persists_lowercase_values():
    _, bind_processor = _execution_mode_type_processors()
    assert bind_processor(ApprovalExecutionMode.DIRECT_AWS) == "direct_aws"
    assert bind_processor(ApprovalExecutionMode.TERRAFORM_IAC) == "terraform_iac"


def test_api_response_serializes_execution_mode_values():
    req = _make_req(execution_mode=ApprovalExecutionMode.TERRAFORM_IAC)
    payload = {
        name: getattr(req, name)
        for name in ApprovalRequestResponse.model_fields
        if name not in ("iac_remediation_run", "requester", "approver")
    }
    resp = ApprovalRequestResponse.model_validate(payload)
    assert resp.model_dump(mode="json")["execution_mode"] == "terraform_iac"


@pytest.mark.asyncio
async def test_create_defaults_to_direct_aws():
    svc, _ = _make_service()
    svc.repository.get_any_by_resource_and_rule = AsyncMock(return_value=None)
    svc.repository.get_active_by_resource_and_rule = AsyncMock(return_value=None)
    created = _make_req(status=ApprovalStatus.PENDING)
    svc.repository.create = AsyncMock(return_value=created)

    result = await svc.create_request(
        aws_account_id=_ACCOUNT,
        requester_id=_USER,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-1",
        resource_type="ebs:volume",
        region="us-east-1",
        evidence={},
    )
    create_payload = svc.repository.create.call_args.args[0]
    assert create_payload["execution_mode"] == ApprovalExecutionMode.DIRECT_AWS
    assert result is created


@pytest.mark.asyncio
async def test_unsupported_rule_terraform_mode_rejected():
    svc, _ = _make_service()
    with pytest.raises(ValueError, match="not supported"):
        await svc.create_request(
            aws_account_id=_ACCOUNT,
            requester_id=_USER,
            rule_id="stop_idle_ec2",
            resource_id="i-1",
            resource_type="ec2:instance",
            region="us-east-1",
            evidence={},
            execution_mode=ApprovalExecutionMode.TERRAFORM_IAC,
        )


@pytest.mark.asyncio
async def test_direct_aws_approve_spawns_execution():
    req = _make_req(execution_mode=ApprovalExecutionMode.DIRECT_AWS)
    svc, req = _make_service(req=req)

    with patch("app.services.approval_service.asyncio.create_task") as create_task:
        with patch.object(svc, "_start_terraform_remediation", new_callable=AsyncMock) as terraform:
            await svc.approve_request(1, _USER)
            terraform.assert_not_awaited()
            create_task.assert_called_once()


@pytest.mark.asyncio
async def test_terraform_approve_creates_remediation_not_execution():
    req = _make_req(execution_mode=ApprovalExecutionMode.TERRAFORM_IAC)
    svc, req = _make_service(req=req)

    with patch("app.services.approval_service.asyncio.create_task") as create_task:
        with patch.object(svc, "_start_terraform_remediation", new_callable=AsyncMock) as terraform:
            result = await svc.approve_request(1, _USER)
            terraform.assert_awaited_once()
            create_task.assert_not_called()
            assert result.status == ApprovalStatus.APPROVED
            updates = [c.args[1].get("status") for c in svc.repository.update.call_args_list]
            assert ApprovalStatus.EXECUTING not in updates


@pytest.mark.asyncio
async def test_terraform_approve_does_not_call_execution_service():
    req = _make_req(execution_mode=ApprovalExecutionMode.TERRAFORM_IAC)
    svc, _ = _make_service(req=req)

    run_resp = IacRemediationRunResponse(
        id=99,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        approval_request_id=1,
        aws_account_id=_ACCOUNT,
        terraform_binding_id=10,
        status=IacRemediationRunStatus.GENERATING,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-12345",
        resource_type="ebs:volume",
        default_branch="main",
    )

    with patch(
        "app.services.approval_service.IacRemediationRunRepository"
    ) as run_repo_cls:
        run_repo_cls.return_value.get_latest_for_approval = AsyncMock(return_value=None)
        with patch(
            "app.services.approval_service.IacRemediationService"
        ) as iac_cls:
            iac_cls.return_value.create_run = AsyncMock(return_value=run_resp)
            await svc.approve_request(1, _USER)
            iac_cls.return_value.create_run.assert_awaited_once()


@pytest.mark.asyncio
async def test_duplicate_remediation_not_created_on_approve():
    req = _make_req(execution_mode=ApprovalExecutionMode.TERRAFORM_IAC)
    svc, _ = _make_service(req=req)
    existing_run = MagicMock(id=50)

    with patch("app.services.approval_service.IacRemediationRunRepository") as run_repo_cls:
        run_repo_cls.return_value.get_latest_for_approval = AsyncMock(return_value=existing_run)
        with patch("app.services.approval_service.IacRemediationService") as iac_cls:
            await svc._start_terraform_remediation(req, _USER)
            iac_cls.return_value.create_run.assert_not_called()


@pytest.mark.asyncio
async def test_to_response_includes_remediation_summary():
    req = _make_req(execution_mode=ApprovalExecutionMode.TERRAFORM_IAC)
    svc, _ = _make_service(req=req)
    run = MagicMock(id=77, status=IacRemediationRunStatus.GENERATING)

    with patch("app.services.approval_service.IacRemediationRunRepository") as run_repo_cls:
        run_repo_cls.return_value.get_latest_for_approval = AsyncMock(return_value=run)
        resp = await svc.to_response(req)
    assert resp.execution_mode == ApprovalExecutionMode.TERRAFORM_IAC
    assert resp.iac_remediation_run is not None
    assert resp.iac_remediation_run.id == 77
    assert resp.iac_remediation_run.status == IacRemediationRunStatus.GENERATING


@pytest.mark.asyncio
async def test_ownership_enforced_on_approve():
    svc, _ = _make_service()
    svc._get_request_owned_by = AsyncMock(side_effect=ValueError("Access denied to this approval request"))
    with pytest.raises(ValueError, match="Access denied"):
        await svc.approve_request(1, 99)


@pytest.mark.asyncio
async def test_background_execution_skipped_for_non_executing():
    """Idempotent guard on execute_approval_request_background."""
    with patch("app.services.approval_service.AsyncSessionLocal") as session_local:
        session = AsyncMock()
        session_local.return_value.__aenter__.return_value = session
        repo = MagicMock()
        repo.get_by_id_locked = AsyncMock(
            return_value=_make_req(status=ApprovalStatus.APPROVED),
        )
        with patch("app.services.approval_service.ApprovalRequestRepository", return_value=repo):
            with patch("app.services.execution.ExecutionService") as exec_cls:
                await execute_approval_request_background(1)
                exec_cls.assert_not_called()
