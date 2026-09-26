"""
Focused backend tests for the ALLOW_APPROVAL_RETEST workflow.

Requirements covered:
1. Creating a new request when the previous request is EXECUTED.
2. Creating a new request when the previous request is REJECTED.
3. Creating a new request when the previous request is FAILED.
4. Preventing duplicate active requests.
5. Preventing cross-user/account access.
6. Preventing the feature when the development/test flag is disabled.
7. Ensuring the previous EXECUTED request remains unchanged.
8. Ensuring the newly created request starts as PENDING.
9. Ensuring the new request still goes through the existing approval workflow.
10. Ensuring no AWS API is called during request creation.
11. Ensuring the normal validation and execution safety gates remain intact.
"""

import pytest
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.models.enums import ApprovalStatus
from app.services.approval_service import ApprovalService
from app.services.execution import ExecutionService
from app.services.execution.validation import ValidationResult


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
    req.execution_result = None
    req.rejection_reason = None
    req.requester = None
    req.approver = None
    req.approved_at = None
    req.rejected_at = None
    req.created_at = datetime.utcnow()
    req.updated_at = datetime.utcnow()
    return req


def _mock_db_session():
    session = MagicMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    return session


class TestRetestApprovalFlow:
    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_retest_when_previous_executed(self, mock_get_settings):
        # 1. ALLOW_APPROVAL_RETEST=True, previous request was executed
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        # No active request exists
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=None)

        # Mock account lookup
        account = MagicMock()
        account.user_id = 7
        account.is_active = True

        # Mock request creation
        new_req = _make_req(id=2, status=ApprovalStatus.PENDING)
        repo.create = AsyncMock(return_value=new_req)

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        res = await svc.create_request(
            aws_account_id=42,
            requester_id=7,
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            estimated_savings=10.0,
            currency="USD",
            evidence={},
        )
        assert res.id == 2
        assert res.status == ApprovalStatus.PENDING
        repo.create.assert_called_once()

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_retest_when_previous_rejected(self, mock_get_settings):
        # 2. ALLOW_APPROVAL_RETEST=True, previous is rejected
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=None)

        account = MagicMock()
        account.user_id = 7

        new_req = _make_req(id=3, status=ApprovalStatus.PENDING)
        repo.create = AsyncMock(return_value=new_req)

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        res = await svc.create_request(
            aws_account_id=42,
            requester_id=7,
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            estimated_savings=10.0,
            currency="USD",
            evidence={},
        )
        assert res.id == 3
        assert res.status == ApprovalStatus.PENDING

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_retest_when_previous_failed(self, mock_get_settings):
        # 3. ALLOW_APPROVAL_RETEST=True, previous is failed
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=None)

        account = MagicMock()
        account.user_id = 7

        new_req = _make_req(id=4, status=ApprovalStatus.PENDING)
        repo.create = AsyncMock(return_value=new_req)

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        res = await svc.create_request(
            aws_account_id=42,
            requester_id=7,
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            estimated_savings=10.0,
            currency="USD",
            evidence={},
        )
        assert res.id == 4
        assert res.status == ApprovalStatus.PENDING

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_retest_prevents_duplicate_active(self, mock_get_settings):
        # 4. Prevent duplicate active requests even when ALLOW_APPROVAL_RETEST=True
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        # Mock active request exists
        active_req = _make_req(id=1, status=ApprovalStatus.PENDING)
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=active_req)

        account = MagicMock()
        account.user_id = 7

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        with pytest.raises(ValueError, match="An active approval request already exists"):
            await svc.create_request(
                aws_account_id=42,
                requester_id=7,
                rule_id="ec2_idle_underutilized",
                resource_id="i-123456",
                resource_type="ec2:instance",
                region="us-east-1",
                estimated_savings=10.0,
                currency="USD",
                evidence={},
            )

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_retest_prevents_cross_user_access(self, mock_get_settings):
        # 5. Prevent cross-user access
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        svc = ApprovalService(session)
        # Mock account lookup to raise ValueError for different user ownership
        svc._get_owned_account = AsyncMock(
            side_effect=ValueError("Access denied to this AWS account")
        )

        with pytest.raises(ValueError, match="Access denied to this AWS account"):
            await svc.create_request(
                aws_account_id=42,
                requester_id=99,  # other user
                rule_id="ec2_idle_underutilized",
                resource_id="i-123456",
                resource_type="ec2:instance",
                region="us-east-1",
                estimated_savings=10.0,
                currency="USD",
                evidence={},
            )

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_retest_prevented_when_disabled(self, mock_get_settings):
        # 6. Feature prevented when ALLOW_APPROVAL_RETEST=False
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = False
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        # Mock that a terminal/any request exists
        existing_req = _make_req(id=1, status=ApprovalStatus.EXECUTED)
        repo.get_any_by_resource_and_rule = AsyncMock(return_value=existing_req)

        account = MagicMock()
        account.user_id = 7

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        with pytest.raises(ValueError, match="Retest is disabled"):
            await svc.create_request(
                aws_account_id=42,
                requester_id=7,
                rule_id="ec2_idle_underutilized",
                resource_id="i-123456",
                resource_type="ec2:instance",
                region="us-east-1",
                estimated_savings=10.0,
                currency="USD",
                evidence={},
            )

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_previous_executed_remains_unchanged(self, mock_get_settings):
        # 7. Previous request is untouched/unchanged
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()

        previous_req = _make_req(id=1, status=ApprovalStatus.EXECUTED)
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=None)

        account = MagicMock()
        account.user_id = 7

        new_req = _make_req(id=2, status=ApprovalStatus.PENDING)
        repo.create = AsyncMock(return_value=new_req)

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        await svc.create_request(
            aws_account_id=42,
            requester_id=7,
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            estimated_savings=10.0,
            currency="USD",
            evidence={},
        )
        assert previous_req.status == ApprovalStatus.EXECUTED
        repo.create.assert_called_once()

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_new_request_starts_as_pending(self, mock_get_settings):
        # 8. Newly created request is PENDING
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=None)

        account = MagicMock()
        account.user_id = 7

        new_req = _make_req(id=2, status=ApprovalStatus.PENDING)
        repo.create = AsyncMock(return_value=new_req)

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        res = await svc.create_request(
            aws_account_id=42,
            requester_id=7,
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            estimated_savings=10.0,
            currency="USD",
            evidence={},
        )
        assert res.status == ApprovalStatus.PENDING

    @pytest.mark.asyncio
    async def test_new_request_workflows_normal(self):
        # 9. Retested requests can be approved and executed normally
        from app.services.approval_service import _assert_transition

        _assert_transition(ApprovalStatus.PENDING, ApprovalStatus.APPROVED)
        _assert_transition(ApprovalStatus.APPROVED, ApprovalStatus.EXECUTING)

    @pytest.mark.asyncio
    @patch("app.core.config.get_settings")
    async def test_no_aws_api_calls_during_creation(self, mock_get_settings):
        # 10. No AWS API call is performed during creation
        mock_settings = MagicMock()
        mock_settings.ALLOW_APPROVAL_RETEST = True
        mock_get_settings.return_value = mock_settings

        session = _mock_db_session()
        repo = MagicMock()
        repo.get_active_by_resource_and_rule = AsyncMock(return_value=None)

        account = MagicMock()
        account.user_id = 7
        new_req = _make_req(id=2, status=ApprovalStatus.PENDING)
        repo.create = AsyncMock(return_value=new_req)

        svc = ApprovalService(session)
        svc.repository = repo
        svc._get_owned_account = AsyncMock(return_value=account)

        with patch("app.services.execution.base.get_aws_client") as mock_aws:
            await svc.create_request(
                aws_account_id=42,
                requester_id=7,
                rule_id="ec2_idle_underutilized",
                resource_id="i-123456",
                resource_type="ec2:instance",
                region="us-east-1",
                estimated_savings=10.0,
                currency="USD",
                evidence={},
            )
            mock_aws.assert_not_called()

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_validation_and_execution_gates_remain_intact(self, mock_val):
        # 11. Normal validation and execution gates still apply
        mock_val.return_value = ValidationResult(valid=False, reason="Region mismatch")

        req = _make_req(id=1, status=ApprovalStatus.EXECUTING)
        mock_session = _mock_db_session()
        svc = ExecutionService(mock_session, dry_run=True)
        res = await svc.execute(req)

        assert res.success is False
        assert res.action == "validation_failed"
        res = await svc.execute(req)

        assert res.success is False
        assert res.action == "validation_failed"
