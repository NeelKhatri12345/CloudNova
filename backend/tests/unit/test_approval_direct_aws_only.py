"""Regression: approvals use direct AWS execution only (no Terraform/IaC)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.approval_request import ApprovalRequest
from app.models.enums import ApprovalStatus
from app.schemas.approval import ApprovalRequestCreate, ApprovalRequestResponse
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
        return _make_req(status=lock_state["status"])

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


def test_approval_request_model_has_no_execution_mode_column():
    assert "execution_mode" not in ApprovalRequest.__table__.c


def test_approval_create_schema_has_no_execution_mode_field():
    assert "execution_mode" not in ApprovalRequestCreate.model_fields
    assert "execution_mode" not in ApprovalRequestResponse.model_fields
    assert "iac_remediation_run" not in ApprovalRequestResponse.model_fields


@pytest.mark.asyncio
async def test_approve_spawns_direct_execution_not_terraform():
    req = _make_req()
    svc, _ = _make_service(req=req)

    with patch("app.services.approval_service.asyncio.create_task") as create_task:
        await svc.approve_request(1, _USER)
        create_task.assert_called_once()
        assert create_task.call_args.args[0].__name__ == "execute_approval_request_background"


@pytest.mark.asyncio
async def test_create_request_does_not_accept_execution_mode_kwarg():
    svc, _ = _make_service()
    svc.repository.get_any_by_resource_and_rule = AsyncMock(return_value=None)
    created = _make_req()
    svc.repository.create = AsyncMock(return_value=created)

    with patch("app.core.config.get_settings") as gs:
        gs.return_value = MagicMock(ALLOW_APPROVAL_RETEST=False)
        await svc.create_request(
            aws_account_id=_ACCOUNT,
            requester_id=_USER,
            rule_id="ebs_gp2_to_gp3",
            resource_id="vol-1",
            resource_type="ebs:volume",
            region="us-east-1",
            evidence={},
        )

    payload = svc.repository.create.await_args.args[0]
    assert "execution_mode" not in payload


def test_openapi_has_no_terraform_routes():
    from fastapi.testclient import TestClient
    from unittest.mock import AsyncMock, patch

    from app.main import app

    patches = (
        patch("app.main.start_scheduler", new=AsyncMock()),
        patch("app.main.stop_scheduler", new=AsyncMock()),
        patch("app.main.start_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.stop_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.dispose_engine", new=AsyncMock()),
    )
    with patches[0], patches[1], patches[2], patches[3], patches[4]:
        client = TestClient(app)
        paths = client.get("/openapi.json").json().get("paths", {})
    terraform_paths = [p for p in paths if "terraform" in p.lower()]
    assert terraform_paths == []


@pytest.mark.asyncio
async def test_background_execution_skipped_for_non_executing():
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
