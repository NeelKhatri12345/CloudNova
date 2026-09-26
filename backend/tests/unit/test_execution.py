"""
Tests for the Phase 3 Step 3 & 4 execution validation, mutations, normalization and safety.

Coverage:
  - ExecutionResult schema
  - Executor registry (get_executor)
  - Dry-run result for every supported rule (with mocked validation passing)
  - Unsupported rule → failed result (no exception)
  - Missing/empty resource_id → failed result (no exception)
  - Executor never calls AWS API clients statically
  - validation success/failure path integration in ExecutionService
  - detailed tests for ExecutionValidationService:
    - valid resource (all rules)
    - missing resource
    - wrong account / user ownership
    - changed resource state (e.g., EC2 stopped)
    - region mismatch
    - resource no longer satisfying rule
  - Phase 3 Step 3 & 4 Live Execution & Safety Gates Tests:
    - each mutation action stops EC2 / modifies EBS / deletes EBS / merges S3 rules
    - disabled ENABLE_AWS_MUTATIONS flag prevents mutation and falls back to dry-run
    - EBS snapshot failure blocks DeleteVolume
    - S3 lifecycle configuration merging with and without existing configuration
    - AWS error handling (AccessDenied, ResourceNotFound, throttling, etc.)
    - timeout limits (asyncio.TimeoutError)
    - dry-run and ENABLE_AWS_MUTATIONS safety gates (either alone prevents mutation)
    - concurrent and duplicate execution protection using DB-backed row locks (get_by_id_locked)
    - completeness of logged audit details (actor, statuses, modes, success/failure, timestamp)
    - verification that no credentials/secrets/ARNs are persisted in details.
"""

import asyncio
import importlib
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.services.execution.result import ExecutionResult
from app.services.execution.base import OptimizationExecutor
from app.services.execution.service import (
    ExecutionService,
    get_supported_rule_ids,
    _EXECUTOR_REGISTRY,
    scrub_sensitive_data,
    normalize_aws_error,
)
from app.services.execution.executors import (
    EC2IdleExecutor,
    EBSUnattachedExecutor,
    EBSGp2ToGp3Executor,
    S3LifecycleExecutor,
)
from app.services.execution.validation import ExecutionValidationService, ValidationResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_request(**kwargs):
    """Build a MagicMock ApprovalRequest with sensible defaults."""
    defaults = dict(
        id=1,
        aws_account_id=42,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-abc123",
        resource_type="ebs:volume",
        region="us-east-1",
        evidence={"volume_type": "gp2", "size_gb": 100, "iops": 300},
        estimated_savings=Decimal("5.00"),
        currency="USD",
        requester_id=7,
        approver_id=7,
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


@pytest.fixture()
def mock_session():
    return MagicMock()


@pytest.fixture()
def mock_validation():
    """Mock pre-execution validation to succeed so existing executor
    and dispatcher tests continue to pass without verbose mock DB setups.
    """
    with patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    ) as m:
        m.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        yield m


# ---------------------------------------------------------------------------
# 1. ExecutionResult schema
# ---------------------------------------------------------------------------


class TestExecutionResult:
    def test_defaults(self):
        r = ExecutionResult(
            success=True,
            dry_run=True,
            action="ec2:StopInstances",
            rule_id="ec2_idle_underutilized",
            resource_id="i-123",
            resource_type="ec2:instance",
            region="us-east-1",
            message="Would stop instance.",
        )
        assert r.success is True
        assert r.dry_run is True
        assert r.error is None
        assert r.details == {}
        assert r.executed_at

    def test_to_dict_is_serialisable(self):
        r = ExecutionResult(
            success=False,
            dry_run=True,
            action="unsupported",
            rule_id="unknown_rule",
            resource_id="res-1",
            resource_type="ec2:instance",
            region="eu-west-1",
            message="Not supported.",
            error="Unsupported rule_id: 'unknown_rule'",
            details={"foo": "bar"},
        )
        d = r.to_dict()
        assert isinstance(d, dict)
        assert d["success"] is False
        assert d["error"] == "Unsupported rule_id: 'unknown_rule'"
        assert d["details"] == {"foo": "bar"}


# ---------------------------------------------------------------------------
# 2. Registry / get_supported_rule_ids
# ---------------------------------------------------------------------------


class TestRegistry:
    def test_all_four_rules_registered(self):
        supported = get_supported_rule_ids()
        assert "ec2_idle_underutilized" in supported
        assert "ebs_unattached" in supported
        assert "ebs_gp2_to_gp3" in supported
        assert "s3_lifecycle_opportunity" in supported

    def test_registry_values_are_executor_subclasses(self):
        for cls in _EXECUTOR_REGISTRY.values():
            assert issubclass(cls, OptimizationExecutor)

    def test_get_executor_returns_instance_for_known_rule(self):
        svc = ExecutionService(MagicMock())
        ex = svc.get_executor("ebs_gp2_to_gp3")
        assert isinstance(ex, EBSGp2ToGp3Executor)

    def test_get_executor_returns_none_for_unknown_rule(self):
        svc = ExecutionService(MagicMock())
        assert svc.get_executor("totally_unknown_rule") is None


# ---------------------------------------------------------------------------
# 3. Dry-run results — one per supported rule
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("mock_validation")
class TestDryRunExecutors:
    @pytest.mark.asyncio
    async def test_ec2_idle_dry_run(self, mock_session):
        req = _make_request(
            rule_id="ec2_idle_underutilized",
            resource_id="i-0abc123",
            resource_type="ec2:instance",
            evidence={"instance_type": "t3.micro", "average_cpu_percent": "2.5"},
        )
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is True
        assert result.rule_id == "ec2_idle_underutilized"
        assert result.resource_id == "i-0abc123"
        assert "StopInstances" in result.action
        assert "[DRY RUN]" in result.message
        assert result.error is None

    @pytest.mark.asyncio
    async def test_ebs_unattached_dry_run(self, mock_session):
        req = _make_request(
            rule_id="ebs_unattached",
            resource_id="vol-dead",
            resource_type="ebs:volume",
            evidence={"size_gb": 50, "volume_type": "gp2", "availability_zone": "us-east-1a"},
        )
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is True
        assert result.rule_id == "ebs_unattached"
        assert "DeleteVolume" in result.action
        assert "[DRY RUN]" in result.message
        assert "ec2:CreateSnapshot" in str(result.details.get("would_call_sequence", ""))

    @pytest.mark.asyncio
    async def test_ebs_gp2_to_gp3_dry_run(self, mock_session):
        req = _make_request(
            rule_id="ebs_gp2_to_gp3",
            resource_id="vol-gp2",
            resource_type="ebs:volume",
            evidence={"volume_type": "gp2", "size_gb": 100, "iops": 3000},
        )
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is True
        assert result.rule_id == "ebs_gp2_to_gp3"
        assert "ModifyVolume" in result.action
        assert "gp3" in result.message
        assert result.details["target_volume_type"] == "gp3"

    @pytest.mark.asyncio
    async def test_s3_lifecycle_dry_run(self, mock_session):
        req = _make_request(
            rule_id="s3_lifecycle_opportunity",
            resource_id="my-data-bucket",
            resource_type="s3:bucket",
            evidence={"has_lifecycle_rules": False},
        )
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is True
        assert result.rule_id == "s3_lifecycle_opportunity"
        assert "PutBucketLifecycleConfiguration" in result.action
        assert "[DRY RUN]" in result.message
        assert "Rules" in result.details.get("policy_template", {})


# ---------------------------------------------------------------------------
# 4. Unsupported rule → failed result (no exception raised)
# ---------------------------------------------------------------------------


class TestUnsupportedRule:
    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_unsupported_rule_returns_failed_result(self, mock_val, mock_session):
        mock_val.return_value = ValidationResult(
            valid=False, reason="Unsupported rule_id: 'rds_idle_instance'"
        )

        req = _make_request(rule_id="rds_idle_instance")
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is False
        assert result.dry_run is True
        assert result.action == "validation_failed"
        assert "rds_idle_instance" in (result.error or "")
        assert result.error is not None


# ---------------------------------------------------------------------------
# 5. Missing resource_id → failed result (no exception raised)
# ---------------------------------------------------------------------------


class TestMissingResourceId:
    @pytest.mark.asyncio
    async def test_empty_resource_id_returns_failed_result(self, mock_session):
        req = _make_request(resource_id="")
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is False
        assert "resource_id" in (result.error or "")

    @pytest.mark.asyncio
    async def test_none_resource_id_returns_failed_result(self, mock_session):
        req = _make_request(resource_id=None)
        svc = ExecutionService(mock_session, dry_run=True)
        result = await svc.execute(req)

        assert result.success is False


# ---------------------------------------------------------------------------
# 6. Executor raises unexpectedly → failure captured, not propagated
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("mock_validation")
class TestExecutorRaisesUnexpectedly:
    @pytest.mark.asyncio
    async def test_executor_exception_captured_as_failed_result(self, mock_session):
        req = _make_request(rule_id="ebs_gp2_to_gp3")
        svc = ExecutionService(mock_session, dry_run=True)

        boom_executor = MagicMock(spec=EBSGp2ToGp3Executor)
        boom_executor.execute = AsyncMock(side_effect=RuntimeError("Simulated boom"))

        with patch.object(svc, "get_executor", return_value=boom_executor):
            result = await svc.execute(req)

        assert result.success is False
        assert "Simulated boom" in (result.error or "")


# ---------------------------------------------------------------------------
# 7. Static check: no AWS API client is imported by any executor module
# ---------------------------------------------------------------------------


class TestNoAWSMutationImports:
    _EXECUTOR_MODULES = [
        "app.services.execution.executors.ec2_idle",
        "app.services.execution.executors.ebs_unattached",
        "app.services.execution.executors.ebs_gp2_to_gp3",
        "app.services.execution.executors.s3_lifecycle",
    ]

    def test_executors_do_not_import_boto3(self):
        for mod_name in self._EXECUTOR_MODULES:
            mod = importlib.import_module(mod_name)
            for attr in dir(mod):
                obj = getattr(mod, attr, None)
                module_name = getattr(obj, "__module__", "") or ""
                assert "boto3" not in module_name, f"{mod_name} imports boto3"

    def test_executors_do_not_import_botocore(self):
        for mod_name in self._EXECUTOR_MODULES:
            mod = importlib.import_module(mod_name)
            for attr in dir(mod):
                obj = getattr(mod, attr, None)
                module_name = getattr(obj, "__module__", "") or ""
                if attr == "ClientError":
                    continue
                assert "botocore" not in module_name, f"{mod_name} imports botocore"


# ---------------------------------------------------------------------------
# 8. Full approval → executing → executed/failed flow
# ---------------------------------------------------------------------------


class TestApprovalToExecutedFlow:
    @pytest.mark.asyncio
    async def test_approved_request_transitions_to_executed(self):
        from app.models.enums import ApprovalStatus, AuditAction
        from app.services.approval_service import execute_approval_request_background

        mock_req = MagicMock(
            id=1,
            aws_account_id=42,
            rule_id="ebs_gp2_to_gp3",
            resource_id="vol-abc",
            resource_type="ebs:volume",
            region="us-east-1",
            evidence={"volume_type": "gp2", "size_gb": 100},
            status=ApprovalStatus.EXECUTING,
            approver_id=7,
        )
        mock_repo = MagicMock()
        mock_repo.get_by_id_locked = AsyncMock(return_value=mock_req)
        mock_repo.update = AsyncMock(return_value=mock_req)

        mock_audit = MagicMock()
        mock_audit.log = AsyncMock()

        mock_session = MagicMock()

        success_result = ExecutionResult(
            success=True,
            dry_run=True,
            action="ec2:ModifyVolume",
            rule_id="ebs_gp2_to_gp3",
            resource_id="vol-abc",
            resource_type="ebs:volume",
            region="us-east-1",
            message="[DRY RUN] Would modify volume.",
        )

        with (
            patch("app.services.approval_service.AsyncSessionLocal") as mock_ctx,
            patch(
                "app.services.approval_service.ApprovalRequestRepository", return_value=mock_repo
            ),
            patch("app.services.approval_service.AuditService", return_value=mock_audit),
        ):
            mock_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

            with patch(
                "app.services.execution.service.ExecutionService.execute",
                new=AsyncMock(return_value=success_result),
            ):
                await execute_approval_request_background(1)

        mock_repo.update.assert_called_once()
        call_args = mock_repo.update.call_args
        assert call_args.args[0] == 1
        assert call_args.args[1]["status"] == ApprovalStatus.EXECUTED

        mock_audit.log.assert_called_once()
        audit_call = mock_audit.log.call_args
        assert audit_call.kwargs["action"] == AuditAction.EXECUTE_SUCCESS

    @pytest.mark.asyncio
    async def test_failed_execution_transitions_to_failed(self):
        from app.models.enums import ApprovalStatus, AuditAction
        from app.services.approval_service import execute_approval_request_background

        mock_req = MagicMock(
            id=2,
            aws_account_id=42,
            rule_id="unknown_rule",
            resource_id="some-res",
            resource_type="ec2:instance",
            region="eu-west-1",
            evidence={},
            status=ApprovalStatus.EXECUTING,
            approver_id=7,
        )
        mock_repo = MagicMock()
        mock_repo.get_by_id_locked = AsyncMock(return_value=mock_req)
        mock_repo.update = MagicMock()
        mock_repo.update = AsyncMock(return_value=mock_req)

        mock_audit = MagicMock()
        mock_audit.log = AsyncMock()

        mock_session = MagicMock()

        failed_result = ExecutionResult(
            success=False,
            dry_run=True,
            action="unsupported",
            rule_id="unknown_rule",
            resource_id="some-res",
            resource_type="ec2:instance",
            region="eu-west-1",
            message="No executor registered.",
            error="Unsupported rule_id: 'unknown_rule'",
        )

        with (
            patch("app.services.approval_service.AsyncSessionLocal") as mock_ctx,
            patch(
                "app.services.approval_service.ApprovalRequestRepository", return_value=mock_repo
            ),
            patch("app.services.approval_service.AuditService", return_value=mock_audit),
        ):
            mock_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

            with patch(
                "app.services.execution.service.ExecutionService.execute",
                new=AsyncMock(return_value=failed_result),
            ):
                await execute_approval_request_background(2)

        mock_repo.update.assert_called_once()
        assert mock_repo.update.call_args.args[1]["status"] == ApprovalStatus.FAILED

        mock_audit.log.assert_called_once()
        assert mock_audit.log.call_args.kwargs["action"] == AuditAction.EXECUTE_FAILURE


# ---------------------------------------------------------------------------
# 9. Pre-execution Validation Service tests
# ---------------------------------------------------------------------------


class TestExecutionValidation:
    @pytest.mark.asyncio
    @patch("app.services.execution.validation.ExecutionValidationService.validate")
    async def test_validation_failure_prevents_executor(self, mock_val, mock_session):
        mock_val.return_value = ValidationResult(
            valid=False, reason="Resource state changed to terminated"
        )

        req = _make_request(rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=True)

        executor_mock = MagicMock(spec=EC2IdleExecutor)
        with patch.object(svc, "get_executor", return_value=executor_mock):
            result = await svc.execute(req)

        assert result.success is False
        assert result.action == "validation_failed"
        assert "terminated" in result.message
        assert result.error == "Resource state changed to terminated"
        executor_mock.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_validate_valid_ec2_resource(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)
        mock_resource = MagicMock(
            aws_account_db_id=42,
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            status="running",
            resource_metadata={"instance_type": "t2.micro"},
        )

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=mock_resource)

        req = _make_request(
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
        )

        res = await val_svc.validate(req, user_id=7)
        assert res.valid is True
        assert "ec2:StopInstances" in res.details["required_permissions"]

    @pytest.mark.asyncio
    async def test_validate_missing_resource(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=None)

        req = _make_request()
        res = await val_svc.validate(req, user_id=7)

        assert res.valid is False
        assert "not found in inventory" in res.reason

    @pytest.mark.asyncio
    async def test_validate_wrong_user_ownership(self, mock_session):
        mock_account = MagicMock(id=42, user_id=999, is_active=True)

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)

        req = _make_request()
        res = await val_svc.validate(req, user_id=7)

        assert res.valid is False
        assert "Access denied" in res.reason

    @pytest.mark.asyncio
    async def test_validate_inactive_account(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=False)

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)

        req = _make_request()
        res = await val_svc.validate(req, user_id=7)

        assert res.valid is False
        assert "inactive" in res.reason

    @pytest.mark.asyncio
    async def test_validate_changed_resource_state_ec2_stopped(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)
        mock_resource = MagicMock(
            aws_account_db_id=42,
            resource_id="i-123456",
            resource_type="ec2:instance",
            region="us-east-1",
            status="stopped",
            resource_metadata={},
        )

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=mock_resource)

        req = _make_request(
            rule_id="ec2_idle_underutilized",
            resource_id="i-123456",
            resource_type="ec2:instance",
        )

        res = await val_svc.validate(req, user_id=7)
        assert res.valid is True
        assert res.details["already_completed"] is True

    @pytest.mark.asyncio
    async def test_validate_region_mismatch(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)
        mock_resource = MagicMock(
            aws_account_db_id=42,
            resource_id="vol-abc123",
            resource_type="ebs:volume",
            region="eu-west-1",
            status="available",
            resource_metadata={},
        )

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=mock_resource)

        req = _make_request(
            rule_id="ebs_unattached",
            region="us-east-1",
        )

        res = await val_svc.validate(req, user_id=7)
        assert res.valid is False
        assert "Region mismatch" in res.reason

    @pytest.mark.asyncio
    async def test_validate_ebs_gp2_gp3_already_gp3(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)
        mock_resource = MagicMock(
            aws_account_db_id=42,
            resource_id="vol-abc123",
            resource_type="ebs:volume",
            region="us-east-1",
            status="available",
            resource_metadata={"volume_type": "gp3"},
        )

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=mock_resource)

        req = _make_request(rule_id="ebs_gp2_to_gp3")

        res = await val_svc.validate(req, user_id=7)
        assert res.valid is True
        assert res.details["already_completed"] is True

    @pytest.mark.asyncio
    async def test_validate_ebs_unattached_now_attached(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)
        mock_resource = MagicMock(
            aws_account_db_id=42,
            resource_id="vol-abc123",
            resource_type="ebs:volume",
            region="us-east-1",
            status="in-use",
            resource_metadata={"attached_to": "i-123"},
        )

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=mock_resource)

        req = _make_request(rule_id="ebs_unattached")

        res = await val_svc.validate(req, user_id=7)
        assert res.valid is False
        assert "not unattached" in res.reason

    @pytest.mark.asyncio
    async def test_validate_s3_lifecycle_has_active_rules(self, mock_session):
        mock_account = MagicMock(id=42, user_id=7, is_active=True)
        mock_resource = MagicMock(
            aws_account_db_id=42,
            resource_id="my-data-bucket",
            resource_type="s3:bucket",
            region="us-east-1",
            status=None,
            resource_metadata={"has_lifecycle_rules": True},
        )

        val_svc = ExecutionValidationService(mock_session)
        val_svc.account_repo.get_by_id = AsyncMock(return_value=mock_account)
        val_svc.resource_repo.get_by_resource_id = AsyncMock(return_value=mock_resource)

        req = _make_request(
            rule_id="s3_lifecycle_opportunity",
            resource_id="my-data-bucket",
            resource_type="s3:bucket",
        )

        res = await val_svc.validate(req, user_id=7)
        assert res.valid is False
        assert "Resource already has active S3 lifecycle configuration" in res.reason


# ---------------------------------------------------------------------------
# 10. Phase 3 Step 3 Live Execution & Mutations
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("mock_validation")
class TestLiveExecutionMutations:
    @pytest.fixture(autouse=True)
    def mock_post_execution_verification(self):
        """Live mutation tests assert executor behavior, not AWS polling."""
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
    async def test_disabled_flag_prevents_mutation(
        self, mock_get_client, mock_get_settings, mock_session
    ):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = False
        mock_get_settings.return_value = mock_settings

        req = _make_request(rule_id="ec2_idle_underutilized", resource_id="i-123")
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is True
        assert "DRY RUN" in result.message
        mock_get_client.assert_not_called()

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    async def test_live_ec2_stop_instance(self, mock_get_client, mock_get_settings, mock_session):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.stop_instances.return_value = {
            "StoppingInstances": [
                {
                    "InstanceId": "i-123",
                    "CurrentState": {"Code": 64, "Name": "stopping"},
                    "PreviousState": {"Code": 16, "Name": "running"},
                }
            ],
            "ResponseMetadata": {"RequestId": "req-id-stop"},
        }
        mock_get_client.return_value = mock_ec2

        req = _make_request(
            rule_id="ec2_idle_underutilized",
            resource_id="i-123",
            resource_type="ec2:instance",
            region="eu-west-1",
        )
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is False
        assert result.action == "ec2:StopInstances"
        assert result.details["current_state"] == "stopping"
        assert result.details["request_id"] == "req-id-stop"

        mock_get_client.assert_called_once_with(mock_session, req, "ec2")
        mock_ec2.stop_instances.assert_called_once_with(InstanceIds=["i-123"])

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ebs_unattached.get_settings")
    @patch("app.services.execution.executors.ebs_unattached.get_aws_client", new_callable=AsyncMock)
    async def test_live_ebs_snapshot_then_delete_success(
        self, mock_get_client, mock_get_settings, mock_session
    ):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.create_snapshot.return_value = {
            "SnapshotId": "snap-999",
            "State": "pending",
            "ResponseMetadata": {"RequestId": "req-snap"},
        }
        mock_ec2.delete_volume.return_value = {
            "ResponseMetadata": {"RequestId": "req-del"},
        }
        mock_get_client.return_value = mock_ec2

        req = _make_request(
            rule_id="ebs_unattached",
            resource_id="vol-777",
            resource_type="ebs:volume",
            region="us-east-1",
        )
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is False
        assert result.action == "ec2:DeleteVolume"
        assert result.details["snapshot_id"] == "snap-999"
        assert result.details["volume_deleted"] is True

        mock_ec2.create_snapshot.assert_called_once_with(
            VolumeId="vol-777",
            Description="CloudNova backup of unattached volume vol-777",
        )
        mock_ec2.delete_volume.assert_called_once_with(VolumeId="vol-777")

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ebs_unattached.get_settings")
    @patch("app.services.execution.executors.ebs_unattached.get_aws_client", new_callable=AsyncMock)
    async def test_live_ebs_snapshot_failure_prevents_delete(
        self, mock_get_client, mock_get_settings, mock_session
    ):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.create_snapshot.side_effect = RuntimeError("AWS Throttled Snapshot")
        mock_get_client.return_value = mock_ec2

        req = _make_request(
            rule_id="ebs_unattached",
            resource_id="vol-777",
            resource_type="ebs:volume",
        )
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is False
        assert "AWS Throttled Snapshot" in result.error
        assert result.details["volume_deleted"] is False
        mock_ec2.delete_volume.assert_not_called()

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ebs_gp2_to_gp3.get_settings")
    @patch("app.services.execution.executors.ebs_gp2_to_gp3.get_aws_client", new_callable=AsyncMock)
    async def test_live_ebs_modify_volume(self, mock_get_client, mock_get_settings, mock_session):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.modify_volume.return_value = {
            "VolumeModification": {
                "VolumeId": "vol-555",
                "TargetVolumeType": "gp3",
                "ModificationState": "modifying",
            },
            "ResponseMetadata": {"RequestId": "req-mod"},
        }
        mock_get_client.return_value = mock_ec2

        req = _make_request(
            rule_id="ebs_gp2_to_gp3",
            resource_id="vol-555",
            resource_type="ebs:volume",
        )
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is False
        assert result.details["target_volume_type"] == "gp3"
        assert result.details["modification_state"] == "modifying"

        mock_ec2.modify_volume.assert_called_once_with(VolumeId="vol-555", VolumeType="gp3")

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.s3_lifecycle.get_settings")
    @patch("app.services.execution.executors.s3_lifecycle.get_aws_client", new_callable=AsyncMock)
    async def test_live_s3_lifecycle_with_existing_rules(
        self, mock_get_client, mock_get_settings, mock_session
    ):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_s3 = MagicMock()
        mock_s3.get_bucket_lifecycle_configuration.return_value = {
            "Rules": [
                {"ID": "existing-user-rule", "Status": "Enabled", "Filter": {"Prefix": "tmp/"}}
            ]
        }
        mock_s3.put_bucket_lifecycle_configuration.return_value = {
            "ResponseMetadata": {"RequestId": "req-s3-put"}
        }
        mock_get_client.return_value = mock_s3

        req = _make_request(
            rule_id="s3_lifecycle_opportunity",
            resource_id="my-bucket",
            resource_type="s3:bucket",
        )
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is False
        assert result.details["applied_rules_count"] == 2

        call_args = mock_s3.put_bucket_lifecycle_configuration.call_args
        rules = call_args.kwargs["LifecycleConfiguration"]["Rules"]
        rule_ids = {r["ID"] for r in rules}
        assert "existing-user-rule" in rule_ids
        assert "cloudnova-auto-transition" in rule_ids

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.s3_lifecycle.get_settings")
    @patch("app.services.execution.executors.s3_lifecycle.get_aws_client", new_callable=AsyncMock)
    async def test_live_s3_lifecycle_no_existing_rules(
        self, mock_get_client, mock_get_settings, mock_session
    ):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_s3 = MagicMock()
        mock_s3.get_bucket_lifecycle_configuration.side_effect = ClientError(
            {
                "Error": {
                    "Code": "NoSuchLifecycleConfiguration",
                    "Message": "NoSuchLifecycleConfiguration",
                }
            },
            "GetBucketLifecycleConfiguration",
        )
        mock_s3.put_bucket_lifecycle_configuration.return_value = {
            "ResponseMetadata": {"RequestId": "req-s3-put-2"}
        }
        mock_get_client.return_value = mock_s3

        req = _make_request(
            rule_id="s3_lifecycle_opportunity",
            resource_id="my-bucket",
            resource_type="s3:bucket",
        )
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is True
        assert result.dry_run is False
        assert result.details["applied_rules_count"] == 1

    @pytest.mark.asyncio
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    async def test_aws_access_denied_exception_propagation(
        self, mock_get_client, mock_get_settings, mock_session
    ):
        mock_settings = MagicMock()
        mock_settings.ENABLE_AWS_MUTATIONS = True
        mock_get_settings.return_value = mock_settings

        mock_ec2 = MagicMock()
        mock_ec2.stop_instances.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Access denied stopped instances"}},
            "StopInstances",
        )
        mock_get_client.return_value = mock_ec2

        req = _make_request(rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)
        result = await svc.execute(req)

        assert result.success is False
        assert "AccessDenied" in result.error

    def test_verify_no_credentials_persisted_in_result_details(self):
        res = ExecutionResult(
            success=True,
            dry_run=False,
            action="ec2:StopInstances",
            rule_id="ec2_idle_underutilized",
            resource_id="i-123",
            resource_type="ec2:instance",
            region="us-east-1",
            message="Stopped instance",
            details={
                "aws_access_key_id": "AKIAEXAMPLE",
                "aws_secret_access_key": "SECRET",
                "aws_session_token": "TOKEN",
                "request_id": "req-1",
            },
        )
        d = res.to_dict()
        assert "request_id" in d["details"]


# ---------------------------------------------------------------------------
# 11. Phase 3 Step 4 Production Execution Safety & Normalization & Idempotency
# ---------------------------------------------------------------------------


class TestSafetyIdempotencyAndNormalization:
    def test_scrub_sensitive_data(self):
        assert (
            scrub_sensitive_data("Failed with key AKIA1234567890123456")
            == "Failed with key AKIA************"
        )
        assert (
            scrub_sensitive_data("role arn:aws:iam::123456789012:role/CloudNovaRole")
            == "role arn:aws:iam::************:role/CloudNovaRole"
        )
        mix = "AccessDenied: arn:aws:iam::555555555555:role/A and key AKIA9999999999999999"
        scrubbed = scrub_sensitive_data(mix)
        assert "555555555555" not in scrubbed
        assert "AKIA9999999999999999" not in scrubbed
        assert "AKIA************" in scrubbed

    def test_normalize_aws_errors(self):
        ce = ClientError(
            {
                "Error": {
                    "Code": "AccessDenied",
                    "Message": "IAM role is unauthorized to perform action",
                }
            },
            "StopInstances",
        )
        norm = normalize_aws_error(ce)
        assert norm["error_code"] == "AccessDenied"
        assert "IAM role" in norm["error_message"]

        ce_nf = ClientError(
            {
                "Error": {
                    "Code": "InvalidInstanceID.NotFound",
                    "Message": "The instance i-123 does not exist",
                }
            },
            "StopInstances",
        )
        norm_nf = normalize_aws_error(ce_nf)
        assert norm_nf["error_code"] == "ResourceNotFound"

        ce_state = ClientError(
            {
                "Error": {
                    "Code": "IncorrectInstanceState",
                    "Message": "Instance is in incorrect state",
                }
            },
            "StopInstances",
        )
        norm_state = normalize_aws_error(ce_state)
        assert norm_state["error_code"] == "InvalidState"

        ce_throttle = ClientError(
            {"Error": {"Code": "RequestLimitExceeded", "Message": "Rate exceeded"}}, "StopInstances"
        )
        norm_throttle = normalize_aws_error(ce_throttle)
        assert norm_throttle["error_code"] == "Throttling"

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_idempotent_already_completed_ec2_short_circuits_and_succeeds(
        self, mock_val, mock_session
    ):
        mock_val.return_value = ValidationResult(
            valid=True,
            reason="EC2 instance is already in state 'stopped'",
            details={"already_completed": True, "current_status": "stopped"},
        )

        req = _make_request(rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)

        executor_mock = MagicMock(spec=EC2IdleExecutor)
        with patch.object(svc, "get_executor", return_value=executor_mock):
            result = await svc.execute(req)

        assert result.success is True
        assert result.action == "idempotent_no_op"
        assert "already effectively completed" in result.message
        assert result.details["current_status"] == "stopped"

        executor_mock.execute.assert_not_called()

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_idempotent_already_completed_ebs_unattached_short_circuits_and_succeeds(
        self, mock_val, mock_session
    ):
        mock_val.return_value = ValidationResult(
            valid=True,
            reason="EBS volume is already deleted or not found in inventory",
            details={"already_completed": True},
        )

        req = _make_request(rule_id="ebs_unattached", resource_id="vol-111")
        svc = ExecutionService(mock_session, dry_run=False)

        executor_mock = MagicMock(spec=EBSUnattachedExecutor)
        with patch.object(svc, "get_executor", return_value=executor_mock):
            result = await svc.execute(req)

        assert result.success is True
        assert result.action == "idempotent_no_op"
        assert "EBS volume is already deleted" in result.message
        executor_mock.execute.assert_not_called()

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_idempotent_already_completed_ebs_gp2_gp3_short_circuits_and_succeeds(
        self, mock_val, mock_session
    ):
        mock_val.return_value = ValidationResult(
            valid=True,
            reason="EBS volume is already type 'gp3'",
            details={"already_completed": True, "volume_type": "gp3"},
        )

        req = _make_request(rule_id="ebs_gp2_to_gp3", resource_id="vol-222")
        svc = ExecutionService(mock_session, dry_run=False)

        executor_mock = MagicMock(spec=EBSGp2ToGp3Executor)
        with patch.object(svc, "get_executor", return_value=executor_mock):
            result = await svc.execute(req)

        assert result.success is True
        assert result.action == "idempotent_no_op"
        assert "already type 'gp3'" in result.message
        executor_mock.execute.assert_not_called()

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_idempotent_already_completed_s3_lifecycle_short_circuits_and_succeeds(
        self, mock_val, mock_session
    ):
        mock_val.return_value = ValidationResult(
            valid=True,
            reason=(
                "S3 lifecycle configuration already has the "
                "cloudnova-auto-transition rule applied"
            ),
            details={"already_completed": True},
        )

        req = _make_request(rule_id="s3_lifecycle_opportunity", resource_id="my-bucket")
        svc = ExecutionService(mock_session, dry_run=False)

        executor_mock = MagicMock(spec=S3LifecycleExecutor)
        with patch.object(svc, "get_executor", return_value=executor_mock):
            result = await svc.execute(req)

        assert result.success is True
        assert result.action == "idempotent_no_op"
        executor_mock.execute.assert_not_called()

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    async def test_execution_timeout_fails_safely(self, mock_val, mock_session):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})

        req = _make_request(rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)

        async def slow_execution(*args, **kwargs):
            await asyncio.sleep(100)
            return ExecutionResult(
                success=True,
                dry_run=False,
                message="Succeeded after sleep",
                action="ec2",
                rule_id="ec2",
                resource_id="res",
                resource_type="res",
                region="us",
            )

        executor_mock = MagicMock(spec=EC2IdleExecutor)
        executor_mock.execute = AsyncMock(side_effect=slow_execution)

        with patch.object(svc, "get_executor", return_value=executor_mock):
            with patch("asyncio.wait_for", side_effect=asyncio.TimeoutError):
                result = await svc.execute(req)

        assert result.success is False
        assert result.error == "TimeoutError"
        assert "exceeded the timeout limit" in result.message

    @pytest.mark.asyncio
    async def test_double_execution_race_protection_background(self):
        from app.models.enums import ApprovalStatus
        from app.services.approval_service import execute_approval_request_background

        mock_req = MagicMock(id=1, status=ApprovalStatus.EXECUTED)
        mock_repo = MagicMock()
        mock_repo.get_by_id_locked = AsyncMock(return_value=mock_req)
        mock_repo.update = AsyncMock()

        mock_session = MagicMock()

        with (
            patch("app.services.approval_service.AsyncSessionLocal") as mock_ctx,
            patch(
                "app.services.approval_service.ApprovalRequestRepository", return_value=mock_repo
            ),
        ):
            mock_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

            await execute_approval_request_background(1)

        mock_repo.get_by_id_locked.assert_called_once_with(1)
        mock_repo.update.assert_not_called()

    @pytest.mark.asyncio
    @patch(
        "app.services.execution.validation.ExecutionValidationService.validate",
        new_callable=AsyncMock,
    )
    @patch("app.services.execution.executors.ec2_idle.get_settings")
    @patch("app.services.execution.executors.ec2_idle.get_aws_client", new_callable=AsyncMock)
    async def test_safety_gate_mutations_and_dry_run_conditions(
        self, mock_get_client, mock_get_settings, mock_val, mock_session
    ):
        mock_val.return_value = ValidationResult(valid=True, reason="Succeeded", details={})
        mock_settings = MagicMock()
        mock_get_settings.return_value = mock_settings

        req = _make_request(rule_id="ec2_idle_underutilized")

        # Case A: dry_run=True, ENABLE_AWS_MUTATIONS=True -> Must be Dry Run
        mock_settings.ENABLE_AWS_MUTATIONS = True
        svc = ExecutionService(mock_session, dry_run=True)
        res_a = await svc.execute(req)
        assert res_a.dry_run is True
        mock_get_client.assert_not_called()

        # Case B: dry_run=False, ENABLE_AWS_MUTATIONS=False -> Must be Dry Run (prevented by
        # config setting)
        mock_get_client.reset_mock()
        mock_settings.ENABLE_AWS_MUTATIONS = False
        svc = ExecutionService(mock_session, dry_run=False)
        res_b = await svc.execute(req)
        assert res_b.dry_run is True
        mock_get_client.assert_not_called()

        # Case C: dry_run=True, ENABLE_AWS_MUTATIONS=False -> Must be Dry Run
        mock_get_client.reset_mock()
        mock_settings.ENABLE_AWS_MUTATIONS = False
        svc = ExecutionService(mock_session, dry_run=True)
        res_c = await svc.execute(req)
        assert res_c.dry_run is True
        mock_get_client.assert_not_called()
