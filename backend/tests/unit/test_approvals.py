"""
Comprehensive tests for the Human Approval workflow — Phase 2.

Coverage:
  - State machine: all valid transitions
  - State machine: all invalid / terminal transitions
  - Security / user isolation
  - Duplicate protection
  - Schema validation
  - Audit trail assertions
  - API layer: HTTP status codes
"""
import pytest
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.core.auth_deps import get_current_active_user
from app.main import app
from app.models.enums import ApprovalExecutionMode, ApprovalStatus, AuditAction
from app.schemas.approval import ApprovalRequestResponse
from app.api.approvals import get_approval_service
from app.api.audit import get_audit_service
from app.services.approval_service import _assert_transition, _VALID_TRANSITIONS

_API = "/api/v1/approvals"
_API_AUDIT = "/api/v1/audit/logs"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_user(user_id: int = 7):
    user = MagicMock()
    user.id = user_id
    user.is_active = True
    user.username = f"user_{user_id}"
    user.email = f"user{user_id}@example.com"
    return user


def _make_req(**kwargs):
    defaults = dict(
        id=1,
        aws_account_id=42,
        requester_id=7,
        approver_id=None,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-12345",
        resource_type="ebs:volume",
        region="us-east-1",
        estimated_savings=Decimal("12.50"),
        currency="USD",
        evidence={"size_gb": 100},
        status=ApprovalStatus.PENDING,
        execution_mode=ApprovalExecutionMode.DIRECT_AWS,
        rejection_reason=None,
        execution_result=None,
        approved_at=None,
        rejected_at=None,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        requester=None,
        approver=None,
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _response_from_req(req) -> ApprovalRequestResponse:
    payload = {
        name: getattr(req, name)
        for name in ApprovalRequestResponse.model_fields
        if name not in ("iac_remediation_run", "requester", "approver")
    }
    return ApprovalRequestResponse.model_validate(payload)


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
def client_user2():
    """A second user — used to test cross-user isolation."""
    user = _mock_user(user_id=99)
    app.dependency_overrides[get_current_active_user] = lambda: user
    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=False
    ) as c:
        yield c
    app.dependency_overrides.clear()


_VALID_PAYLOAD = {
    "aws_account_id": 42,
    "rule_id": "ebs_gp2_to_gp3",
    "resource_id": "vol-12345",
    "resource_type": "ebs:volume",
    "region": "us-east-1",
    "estimated_savings": 12.50,
    "currency": "USD",
    "evidence": {},
}


# ===========================================================================
# 1. STATE MACHINE UNIT TESTS (pure logic, no HTTP)
# ===========================================================================

class TestStateMachineTransitions:
    """Test _assert_transition directly — no I/O."""

    def test_valid_pending_to_approved(self):
        _assert_transition(ApprovalStatus.PENDING, ApprovalStatus.APPROVED)  # must not raise

    def test_valid_pending_to_rejected(self):
        _assert_transition(ApprovalStatus.PENDING, ApprovalStatus.REJECTED)

    def test_valid_approved_to_executing(self):
        _assert_transition(ApprovalStatus.APPROVED, ApprovalStatus.EXECUTING)

    def test_valid_executing_to_executed(self):
        _assert_transition(ApprovalStatus.EXECUTING, ApprovalStatus.EXECUTED)

    def test_valid_executing_to_failed(self):
        _assert_transition(ApprovalStatus.EXECUTING, ApprovalStatus.FAILED)

    def test_invalid_rejected_to_approved(self):
        with pytest.raises(ValueError, match="Cannot transition"):
            _assert_transition(ApprovalStatus.REJECTED, ApprovalStatus.APPROVED)

    def test_invalid_rejected_to_executing(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.REJECTED, ApprovalStatus.EXECUTING)

    def test_invalid_executed_to_approved(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.EXECUTED, ApprovalStatus.APPROVED)

    def test_invalid_executed_to_rejected(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.EXECUTED, ApprovalStatus.REJECTED)

    def test_invalid_failed_to_approved(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.FAILED, ApprovalStatus.APPROVED)

    def test_invalid_failed_to_executing(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.FAILED, ApprovalStatus.EXECUTING)

    def test_invalid_pending_to_executed(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.PENDING, ApprovalStatus.EXECUTED)

    def test_invalid_pending_to_failed(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.PENDING, ApprovalStatus.FAILED)

    def test_invalid_executing_to_approved(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.EXECUTING, ApprovalStatus.APPROVED)

    def test_invalid_executing_to_rejected(self):
        with pytest.raises(ValueError):
            _assert_transition(ApprovalStatus.EXECUTING, ApprovalStatus.REJECTED)

    def test_terminal_states_have_no_allowed_transitions(self):
        for terminal in (ApprovalStatus.REJECTED, ApprovalStatus.EXECUTED, ApprovalStatus.FAILED):
            assert _VALID_TRANSITIONS[terminal] == frozenset(), \
                f"Terminal state {terminal} should allow no transitions"


# ===========================================================================
# 2. API: CREATION & VALIDATION
# ===========================================================================

class TestCreateApprovalRequest:
    def test_success_returns_201(self, client):
        svc = MagicMock()
        req = _make_req()
        svc.create_request = AsyncMock(return_value=req)
        svc.to_response = AsyncMock(return_value=_response_from_req(req))
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(_API, json=_VALID_PAYLOAD)
        assert resp.status_code == 201
        assert resp.json()["status"] == "pending"

    def test_invalid_rule_id_rejected(self, client):
        payload = {**_VALID_PAYLOAD, "rule_id": "UPPER-CASE-WITH-DASH"}
        resp = client.post(_API, json=payload)
        assert resp.status_code == 422

    def test_rule_id_too_long_rejected(self, client):
        payload = {**_VALID_PAYLOAD, "rule_id": "a" * 65}
        resp = client.post(_API, json=payload)
        assert resp.status_code == 422

    def test_empty_resource_id_rejected(self, client):
        payload = {**_VALID_PAYLOAD, "resource_id": ""}
        resp = client.post(_API, json=payload)
        assert resp.status_code == 422

    def test_negative_savings_rejected(self, client):
        payload = {**_VALID_PAYLOAD, "estimated_savings": -10.0}
        resp = client.post(_API, json=payload)
        assert resp.status_code == 422

    def test_duplicate_active_request_returns_400(self, client):
        svc = MagicMock()
        svc.create_request = AsyncMock(
            side_effect=ValueError("An active approval request already exists")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(_API, json=_VALID_PAYLOAD)
        assert resp.status_code == 400
        assert "active approval request" in resp.json()["detail"]

    def test_wrong_account_returns_404(self, client):
        svc = MagicMock()
        svc.create_request = AsyncMock(
            side_effect=ValueError("AWS account not found or access denied")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(_API, json=_VALID_PAYLOAD)
        assert resp.status_code == 404


# ===========================================================================
# 3. API: APPROVAL STATE TRANSITIONS
# ===========================================================================

class TestApproveRequest:
    def test_pending_to_executing_success(self, client):
        req = _make_req(status=ApprovalStatus.EXECUTING, approver_id=7, approved_at=datetime.utcnow())
        svc = MagicMock()
        svc.approve_request = AsyncMock(return_value=req)
        svc.to_response = AsyncMock(return_value=_response_from_req(req))
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/approve")
        assert resp.status_code == 200
        assert resp.json()["status"] == "executing"

    def test_double_approve_returns_400(self, client):
        svc = MagicMock()
        svc.approve_request = AsyncMock(
            side_effect=ValueError("Cannot transition from 'approved' to 'approved'")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/approve")
        assert resp.status_code == 400

    def test_approve_already_rejected_returns_400(self, client):
        svc = MagicMock()
        svc.approve_request = AsyncMock(
            side_effect=ValueError("Cannot transition from 'rejected' to 'approved'")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/approve")
        assert resp.status_code == 400

    def test_approve_already_executed_returns_400(self, client):
        svc = MagicMock()
        svc.approve_request = AsyncMock(
            side_effect=ValueError("Cannot transition from 'executed' to 'approved'")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/approve")
        assert resp.status_code == 400


class TestRejectRequest:
    def test_pending_to_rejected_success(self, client):
        req = _make_req(status=ApprovalStatus.REJECTED, rejection_reason="Not needed", rejected_at=datetime.utcnow())
        svc = MagicMock()
        svc.reject_request = AsyncMock(return_value=req)
        svc.to_response = AsyncMock(return_value=_response_from_req(req))
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/reject", json={"reason": "Not needed"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "rejected"
        assert resp.json()["rejection_reason"] == "Not needed"

    def test_empty_reason_rejected_by_schema(self, client):
        resp = client.post(f"{_API}/1/reject", json={"reason": ""})
        assert resp.status_code == 422

    def test_whitespace_only_reason_rejected(self, client):
        resp = client.post(f"{_API}/1/reject", json={"reason": "   "})
        assert resp.status_code == 422

    def test_reason_too_long_rejected(self, client):
        resp = client.post(f"{_API}/1/reject", json={"reason": "x" * 1001})
        assert resp.status_code == 422

    def test_reject_already_rejected_returns_400(self, client):
        svc = MagicMock()
        svc.reject_request = AsyncMock(
            side_effect=ValueError("Cannot transition from 'rejected' to 'rejected'")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/reject", json={"reason": "Again"})
        assert resp.status_code == 400

    def test_reject_executed_returns_400(self, client):
        svc = MagicMock()
        svc.reject_request = AsyncMock(
            side_effect=ValueError("Cannot transition from 'executed' to 'rejected'")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/1/reject", json={"reason": "Too late"})
        assert resp.status_code == 400


# ===========================================================================
# 4. SECURITY / USER ISOLATION
# ===========================================================================

class TestUserIsolation:
    def test_cannot_get_another_users_request(self, client):
        svc = MagicMock()
        svc.get_request = AsyncMock(
            side_effect=ValueError("Access denied to this approval request")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.get(f"{_API}/999")
        assert resp.status_code == 403

    def test_cannot_approve_another_users_request(self, client):
        svc = MagicMock()
        svc.approve_request = AsyncMock(
            side_effect=ValueError("Access denied to this approval request")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/999/approve")
        assert resp.status_code == 403

    def test_cannot_reject_another_users_request(self, client):
        svc = MagicMock()
        svc.reject_request = AsyncMock(
            side_effect=ValueError("Access denied to this approval request")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.post(f"{_API}/999/reject", json={"reason": "Hack attempt"})
        assert resp.status_code == 403

    def test_cannot_list_another_users_account(self, client):
        svc = MagicMock()
        svc.list_requests = AsyncMock(
            side_effect=ValueError("AWS account not found or access denied")
        )
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.get(f"{_API}?account_id=9999")
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.post(_API, json=_VALID_PAYLOAD)
        assert resp.status_code == 401


# ===========================================================================
# 5. LIST APPROVALS
# ===========================================================================

class TestListApprovals:
    def test_returns_all_statuses(self, client):
        requests = [
            _make_req(id=1, status=ApprovalStatus.PENDING),
            _make_req(id=2, status=ApprovalStatus.EXECUTED),
            _make_req(id=3, status=ApprovalStatus.REJECTED),
        ]
        svc = MagicMock()
        svc.list_requests = AsyncMock(return_value=requests)
        async def _to_resp(r):
            return _response_from_req(r)

        svc.to_response = AsyncMock(side_effect=_to_resp)
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.get(f"{_API}?account_id=42")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 3
        statuses = {r["status"] for r in body["requests"]}
        assert statuses == {"pending", "executed", "rejected"}

    def test_list_returns_execution_mode_without_error(self, client):
        """Regression: list endpoint must serialize direct_aws execution_mode (DB value form)."""
        req = _make_req(
            id=1,
            status=ApprovalStatus.PENDING,
            execution_mode=ApprovalExecutionMode.DIRECT_AWS,
        )
        svc = MagicMock()
        svc.list_requests = AsyncMock(return_value=[req])

        async def _to_resp(r):
            return _response_from_req(r)

        svc.to_response = AsyncMock(side_effect=_to_resp)
        app.dependency_overrides[get_approval_service] = lambda: svc

        resp = client.get(f"{_API}?account_id=42")
        assert resp.status_code == 200
        assert resp.json()["requests"][0]["execution_mode"] == "direct_aws"

    def test_missing_account_id_returns_422(self, client):
        resp = client.get(_API)
        assert resp.status_code == 422


# ===========================================================================
# 6. AUDIT LOG TESTS
# ===========================================================================

class TestAuditLogs:
    def test_audit_logs_success_returns_empty(self, client):
        svc = MagicMock()
        svc.get_logs_for_user = AsyncMock(return_value=[])
        app.dependency_overrides[get_audit_service] = lambda: svc

        resp = client.get(_API_AUDIT)
        assert resp.status_code == 200
        body = resp.json()
        assert body["logs"] == []
        assert body["total"] == 0

    def test_audit_logs_unauthenticated_returns_401(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.get(_API_AUDIT)
        assert resp.status_code == 401

    def test_audit_service_called_with_user_id(self, client):
        svc = MagicMock()
        svc.get_logs_for_user = AsyncMock(return_value=[])
        app.dependency_overrides[get_audit_service] = lambda: svc

        client.get(_API_AUDIT)
        svc.get_logs_for_user.assert_called_once()
        call_kwargs = svc.get_logs_for_user.call_args
        # The first positional arg is user_id=7
        assert call_kwargs.args[0] == 7
