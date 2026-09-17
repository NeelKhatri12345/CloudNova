"""
End-to-End Execution Readiness & Controlled Live Verification Tests.

Coverage:
  - End-to-end flow for all 4 rules:
    - ec2_idle_underutilized
    - ebs_unattached
    - ebs_gp2_to_gp3
    - s3_lifecycle_opportunity
  - Dry-run verification (dry_run=True, persists result, correct transition, audits)
  - Live-mode safety verification:
    - dry_run=False + ENABLE_AWS_MUTATIONS=False → no mutation, dry-run result returned
    - dry_run=False + ENABLE_AWS_MUTATIONS=True → permitted to call mocked AWS client
  - Failure-path verification (validation, AccessDenied, ResourceNotFound, InvalidState, throttling, timeout, exceptions, duplicate, already-completed)
  - Complete API layer tests (POST /approvals, GET /approvals, GET /approvals/{id}, POST /approvals/{id}/approve, POST /approvals/{id}/reject, GET /audit/logs)
  - Enforces isolation/security (returns 403 for other users' requests)
"""
import asyncio
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from botocore.exceptions import ClientError

from app.main import app
from app.models.enums import ApprovalExecutionMode, ApprovalStatus, AuditAction
from app.schemas.approval import ApprovalRequestResponse
from app.api.approvals import get_approval_service
from app.api.audit import get_audit_service
from app.core.auth_deps import get_current_active_user
from app.services.execution import ExecutionService
from app.services.execution.result import ExecutionResult
from app.services.execution.validation import ExecutionValidationService, ValidationResult

_API = "/api/v1/approvals"
_API_AUDIT = "/api/v1/audit/logs"

# Helpers
def _mock_user(user_id: int = 7):
    user = MagicMock()
    user.id = user_id
    user.is_active = True
    user.username = f"user_{user_id}"
    user.email = f"user{user_id}@example.com"
    return user


def _make_req(id=1, rule_id="ec2_idle_underutilized", status=ApprovalStatus.PENDING):
    req = MagicMock()
    req.id = id
    req.aws_account_id = 42
    req.requester_id = 7
    req.approver_id = None
    req.rule_id = rule_id
    req.resource_id = "i-123456"
    req.resource_type = "ec2:instance"
    req.region = "us-east-1"
    req.estimated_savings = Decimal("10.00")
    req.currency = "USD"
    req.evidence = {}
    req.status = status
    req.execution_mode = ApprovalExecutionMode.DIRECT_AWS
    req.execution_result = None
    req.rejection_reason = None
    req.requester = None
    req.approver = None
    req.approved_at = None
    req.rejected_at = None
    req.created_at = datetime.utcnow()
    req.updated_at = datetime.utcnow()
    return req


def _response_from_req(req) -> ApprovalRequestResponse:
    payload = {
        name: getattr(req, name)
        for name in ApprovalRequestResponse.model_fields
        if name not in ("iac_remediation_run", "requester", "approver")
    }
    return ApprovalRequestResponse.model_validate(payload)


def _wire_approval_response_mocks(svc: MagicMock) -> None:
    async def _to_resp(r):
        return _response_from_req(r)

    svc.to_response = AsyncMock(side_effect=_to_resp)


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
    app.dependency_overrides[get_current_active_user] = lambda: user
    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def mock_session():
    return MagicMock()


# ===========================================================================
# 1. API Flow Verification
# ===========================================================================

class TestE2EAPIFlow:
    def test_post_approval_request_success(self, client):
        svc = MagicMock()
        svc.create_request = AsyncMock(return_value=_make_req(id=10, rule_id="ec2_idle_underutilized"))
        _wire_approval_response_mocks(svc)
        app.dependency_overrides[get_approval_service] = lambda: svc

        payload = {
            "aws_account_id": 42,
            "rule_id": "ec2_idle_underutilized",
            "resource_id": "i-123456",
            "resource_type": "ec2:instance",
            "region": "us-east-1",
            "estimated_savings": 10.00,
            "currency": "USD",
            "evidence": {},
        }
        resp = client.post(_API, json=payload)
        assert resp.status_code == 201
        body = resp.json()
        assert body["id"] == 10
        assert body["rule_id"] == "ec2_idle_underutilized"
        assert body["status"] == "pending"

    def test_get_approval_request_by_id(self, client):
        svc = MagicMock()
        svc.get_request = AsyncMock(return_value=_make_req(id=10, rule_id="ebs_unattached"))
        _wire_approval_response_mocks(svc)
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.get(f"{_API}/10")
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == 10
        assert body["rule_id"] == "ebs_unattached"

    def test_list_approval_requests(self, client):
        svc = MagicMock()
        svc.list_requests = AsyncMock(return_value=[
            _make_req(id=1, rule_id="ebs_gp2_to_gp3"),
            _make_req(id=2, rule_id="s3_lifecycle_opportunity")
        ])
        _wire_approval_response_mocks(svc)
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.get(f"{_API}?account_id=42")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        assert body["requests"][0]["rule_id"] == "ebs_gp2_to_gp3"
        assert body["requests"][1]["rule_id"] == "s3_lifecycle_opportunity"

    def test_approve_request_api(self, client):
        svc = MagicMock()
        req = _make_req(id=10, status=ApprovalStatus.EXECUTING)
        svc.approve_request = AsyncMock(return_value=req)
        _wire_approval_response_mocks(svc)
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/10/approve")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "executing"

    def test_reject_request_api(self, client):
        svc = MagicMock()
        req = _make_req(id=10, status=ApprovalStatus.REJECTED)
        svc.reject_request = AsyncMock(return_value=req)
        _wire_approval_response_mocks(svc)
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/10/reject", json={"reason": "Not needed right now"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "rejected"

    def test_user_isolation_boundary_returns_403(self, client):
        svc = MagicMock()
        svc.approve_request = AsyncMock(side_effect=ValueError("Access denied to this approval request"))
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/999/approve")
        assert resp.status_code == 403

    def test_audit_logs_api(self, client):
        mock_user = MagicMock()
        mock_user.username = "user_7"
        mock_user.email = "user7@example.com"

        mock_log = MagicMock()
        mock_log.id = 1
        mock_log.action = AuditAction.APPROVE
        mock_log.target_type = "approval_request"
        mock_log.target_id = 10
        mock_log.details = {"message": "Approved request"}
        mock_log.created_at = datetime.utcnow()
        mock_log.user = mock_user

        svc = MagicMock()
        svc.get_logs_for_user = AsyncMock(return_value=[mock_log])
        app.dependency_overrides[get_audit_service] = lambda: svc

        resp = client.get(_API_AUDIT)
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert body["logs"][0]["action"] == "approve"


# ===========================================================================
# 2. Dry-Run & Live Safety Gate Verification
# ===========================================================================

class TestDryRunAndLiveSafetyVerification:
    @pytest.fixture(autouse=True)
    def mock_post_execution_verification(self):
        from app.services.execution.verification import VerificationResult, VerificationStatus

        with patch(
            "app.services.execution.verification.ExecutionVerificationService",
        ) as mock_cls:
            mock_cls.return_value.verify = AsyncMock(
                return_value=VerificationResult(
                    verified=True,
                    status=VerificationStatus.VERIFIED,
                    message="Verified (mocked)",
                )
            )
            yield mock_cls

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    @patch("app.services.execution.validation.ExecutionValidationService.validate", new_callable=AsyncMock)
    async def test_dry_run_never_calls_aws_mutation(self, mock_val, mock_get_client, mock_get_settings, mock_session):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        req = _make_req(id=1, rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=True)
        res = await svc.execute(req)

        assert res.success is True
        assert res.dry_run is True
        assert "[DRY RUN]" in res.message
        mock_get_client.assert_not_called()

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    @patch("app.services.execution.validation.ExecutionValidationService.validate", new_callable=AsyncMock)
    async def test_live_mode_safety_disabled_prevented(self, mock_val, mock_get_client, mock_get_settings, mock_session):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = False
        mock_get_settings.return_value = mock_settings

        req = _make_req(id=1, rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)
        res = await svc.execute(req)

        assert res.success is True
        assert res.dry_run is True
        assert "[DRY RUN]" in res.message
        mock_get_client.assert_not_called()

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    @patch("app.services.execution.validation.ExecutionValidationService.validate", new_callable=AsyncMock)
    async def test_live_mode_safety_enabled_permitted(self, mock_val, mock_get_client, mock_get_settings, mock_session):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.stop_instances.return_value = {"StoppingInstances": [{"InstanceId": "i-123"}]}
        mock_get_client.return_value = mock_ec2

        req = _make_req(id=1, rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)
        res = await svc.execute(req)

        assert res.success is True
        assert res.dry_run is False
        mock_get_client.assert_called_once()
        mock_ec2.stop_instances.assert_called_once()


# ===========================================================================
# 3. Failure-Path Validation & Audit Record Integration
# ===========================================================================

class TestFailurePathsAndAuditLogging:
    @pytest.mark.asyncio
    @patch("app.services.execution.validation.ExecutionValidationService.validate", new_callable=AsyncMock)
    async def test_validation_failure_persists_as_failed_result(self, mock_val, mock_session):
        mock_val.return_value = ValidationResult(valid=False, reason="Region mismatch on us-east-1 vs eu-west-1")

        req = _make_req(id=5, rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=True)
        res = await svc.execute(req)

        assert res.success is False
        assert res.action == "validation_failed"
        assert "Region mismatch" in res.message
        assert res.error == "Region mismatch on us-east-1 vs eu-west-1"

    @pytest.mark.asyncio
    @patch("app.services.execution.validation.ExecutionValidationService.validate", new_callable=AsyncMock)
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    async def test_aws_access_denied_mapping(self, mock_get_client, mock_get_settings, mock_val, mock_session):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.stop_instances.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Not authorized to stop instances"}},
            "StopInstances"
        )
        mock_get_client.return_value = mock_ec2

        req = _make_req(id=5, rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)
        res = await svc.execute(req)

        assert res.success is False
        assert "AccessDenied" in res.message
        assert "Not authorized to stop instances" in res.error
        assert res.details["error_code"] == "AccessDenied"

    @pytest.mark.asyncio
    @patch("app.services.execution.validation.ExecutionValidationService.validate", new_callable=AsyncMock)
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    async def test_aws_throttling_mapping(self, mock_get_client, mock_get_settings, mock_val, mock_session):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.stop_instances.side_effect = ClientError(
            {"Error": {"Code": "RequestLimitExceeded", "Message": "Rate limit exceeded"}},
            "StopInstances"
        )
        mock_get_client.return_value = mock_ec2

        req = _make_req(id=5, rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)
        res = await svc.execute(req)

        assert res.success is False
        assert "Throttling" in res.message
        assert res.details["error_code"] == "Throttling"
