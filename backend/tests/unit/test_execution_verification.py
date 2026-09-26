"""
Tests for post-execution verification (ExecutionVerificationService).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.services.execution.result import ExecutionResult
from app.services.execution.verification import (
    ExecutionVerificationService,
    VerificationStatus,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_request(**kwargs):
    defaults = dict(
        id=1,
        aws_account_id=42,
        rule_id="ec2_idle_underutilized",
        resource_id="i-abc123",
        resource_type="ec2:instance",
        region="us-east-1",
        evidence={},
        requester_id=7,
        approver_id=7,
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _exec_result(**kwargs):
    defaults = dict(
        success=True,
        dry_run=False,
        action="ec2:StopInstances",
        rule_id="ec2_idle_underutilized",
        resource_id="i-abc123",
        resource_type="ec2:instance",
        region="us-east-1",
        message="Stopped instance",
        details={},
    )
    defaults.update(kwargs)
    return ExecutionResult(**defaults)


@pytest.fixture()
def mock_session():
    return MagicMock()


@pytest.fixture()
def verifier():
    return ExecutionVerificationService()


# ---------------------------------------------------------------------------
# EC2
# ---------------------------------------------------------------------------


class TestEc2Verification:
    @pytest.mark.asyncio
    async def test_instance_becomes_stopped(self, verifier, mock_session):
        mock_ec2 = MagicMock()
        states = iter(["stopping", "stopped"])

        def describe_instances(**_kwargs):
            return {"Reservations": [{"Instances": [{"State": {"Name": next(states, "stopped")}}]}]}

        mock_ec2.describe_instances.side_effect = describe_instances

        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=mock_ec2),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(return_value=(True, "stopped", "success")),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(),
                _exec_result(details={"current_state": "stopping"}),
            )

        assert result.verified is True
        assert result.status == VerificationStatus.VERIFIED

    @pytest.mark.asyncio
    async def test_already_stopped_idempotent(self, verifier, mock_session):
        mock_ec2 = MagicMock()
        mock_ec2.describe_instances.return_value = {
            "Reservations": [{"Instances": [{"State": {"Name": "stopped"}}]}]
        }

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_ec2),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(),
                _exec_result(),
            )

        assert result.verified is True
        assert result.status == VerificationStatus.IDEMPOTENT

    @pytest.mark.asyncio
    async def test_verification_timeout(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(return_value=(False, "stopping", "timeout")),
            ),
            patch(
                "app.services.execution.verification.run_blocking",
                new=AsyncMock(return_value="stopping"),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(),
                _exec_result(),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.TIMEOUT

    @pytest.mark.asyncio
    async def test_access_denied(self, verifier, mock_session):
        mock_ec2 = MagicMock()
        mock_ec2.describe_instances.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Denied"}},
            "DescribeInstances",
        )

        async def _run_blocking(fn, *args, **kwargs):
            return fn()

        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=mock_ec2),
            ),
            patch(
                "app.services.execution.verification.run_blocking",
                new=_run_blocking,
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(),
                _exec_result(),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.ACCESS_DENIED


# ---------------------------------------------------------------------------
# EBS unattached
# ---------------------------------------------------------------------------


class TestEbsUnattachedVerification:
    @pytest.mark.asyncio
    async def test_snapshot_completed_and_volume_gone(self, verifier, mock_session):
        mock_ec2 = MagicMock()

        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=mock_ec2),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(
                    side_effect=[
                        (True, "completed", "success"),
                        (True, "gone", "success"),
                    ]
                ),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                    action="ec2:DeleteVolume",
                    details={"snapshot_id": "snap-1"},
                ),
            )

        assert result.verified is True
        assert result.status == VerificationStatus.VERIFIED

    @pytest.mark.asyncio
    async def test_volume_deletion_timeout(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(
                    side_effect=[
                        (True, "completed", "success"),
                        (False, "deleting", "timeout"),
                    ]
                ),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                    action="ec2:DeleteVolume",
                    details={"snapshot_id": "snap-1"},
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.TIMEOUT
        assert result.details["volume_state"] == "deleting"

    @pytest.mark.asyncio
    async def test_snapshot_verification_failure(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(return_value=(False, "error", "failed")),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                    action="ec2:DeleteVolume",
                    details={"snapshot_id": "snap-1"},
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.FAILED

    @pytest.mark.asyncio
    async def test_volume_not_found_is_success_terminal(self, verifier, mock_session):
        mock_ec2 = MagicMock()

        def read_volume():
            raise ClientError(
                {"Error": {"Code": "InvalidVolume.NotFound", "Message": "Not found"}},
                "DescribeVolumes",
            )

        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=mock_ec2),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(
                    side_effect=[
                        (True, "completed", "success"),
                        (True, "gone", "success"),
                    ]
                ),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_unattached",
                    resource_id="vol-1",
                    resource_type="ebs:volume",
                    action="ec2:DeleteVolume",
                    details={"snapshot_id": "snap-1"},
                ),
            )

        assert result.verified is True


# ---------------------------------------------------------------------------
# EBS gp2 → gp3
# ---------------------------------------------------------------------------


class TestEbsGp2ToGp3Verification:
    @pytest.mark.asyncio
    async def test_modification_completes_gp3(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(return_value=(True, "completed", "success")),
            ),
            patch(
                "app.services.execution.verification.run_blocking",
                new=AsyncMock(side_effect=["gp2", "gp3"]),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp2",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp2",
                    resource_type="ebs:volume",
                    action="ec2:ModifyVolume",
                    details={"modification_state": "modifying"},
                ),
            )

        assert result.verified is True
        assert result.details["volume_type"] == "gp3"

    @pytest.mark.asyncio
    async def test_modification_timeout(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification._poll_until",
                new=AsyncMock(return_value=(False, "modifying", "timeout")),
            ),
            patch(
                "app.services.execution.verification.run_blocking",
                new=AsyncMock(side_effect=["gp2", "gp2"]),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp2",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp2",
                    resource_type="ebs:volume",
                    action="ec2:ModifyVolume",
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.TIMEOUT

    @pytest.mark.asyncio
    async def test_already_gp3_idempotent(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification.run_blocking",
                new=AsyncMock(return_value="gp3"),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp3",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp3",
                    resource_type="ebs:volume",
                    action="ec2:ModifyVolume",
                ),
            )

        assert result.verified is True
        assert result.status == VerificationStatus.IDEMPOTENT

    @pytest.mark.asyncio
    async def test_aws_failure(self, verifier, mock_session):
        with (
            patch(
                "app.services.execution.verification.get_aws_client",
                new=AsyncMock(return_value=MagicMock()),
            ),
            patch(
                "app.services.execution.verification.run_blocking",
                new=AsyncMock(
                    side_effect=ClientError(
                        {"Error": {"Code": "Throttling", "Message": "Slow down"}},
                        "DescribeVolumesModifications",
                    )
                ),
            ),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp2",
                    resource_type="ebs:volume",
                ),
                _exec_result(
                    rule_id="ebs_gp2_to_gp3",
                    resource_id="vol-gp2",
                    resource_type="ebs:volume",
                    action="ec2:ModifyVolume",
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.THROTTLING


# ---------------------------------------------------------------------------
# S3 lifecycle
# ---------------------------------------------------------------------------


class TestS3LifecycleVerification:
    @pytest.mark.asyncio
    async def test_expected_lifecycle_rule_verified(self, verifier, mock_session):
        mock_s3 = MagicMock()
        mock_s3.get_bucket_lifecycle_configuration.return_value = {
            "Rules": [
                {
                    "ID": "cloudnova-auto-transition",
                    "Status": "Enabled",
                    "Filter": {"Prefix": ""},
                    "Transitions": [
                        {"Days": 90, "StorageClass": "STANDARD_IA"},
                        {"Days": 180, "StorageClass": "GLACIER"},
                    ],
                }
            ]
        }

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_s3),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                ),
                _exec_result(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                    action="s3:PutBucketLifecycleConfiguration",
                ),
            )

        assert result.verified is True
        assert result.status == VerificationStatus.VERIFIED

    @pytest.mark.asyncio
    async def test_expected_rule_missing(self, verifier, mock_session):
        mock_s3 = MagicMock()
        mock_s3.get_bucket_lifecycle_configuration.return_value = {"Rules": []}

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_s3),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                ),
                _exec_result(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                    action="s3:PutBucketLifecycleConfiguration",
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.FAILED

    @pytest.mark.asyncio
    async def test_unrelated_rules_preserved(self, verifier, mock_session):
        mock_s3 = MagicMock()
        mock_s3.get_bucket_lifecycle_configuration.return_value = {
            "Rules": [
                {"ID": "user-rule", "Status": "Enabled", "Filter": {"Prefix": "logs/"}},
                {
                    "ID": "cloudnova-auto-transition",
                    "Status": "Enabled",
                    "Filter": {"Prefix": ""},
                    "Transitions": [
                        {"Days": 90, "StorageClass": "STANDARD_IA"},
                        {"Days": 180, "StorageClass": "GLACIER"},
                    ],
                },
            ]
        }

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_s3),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                ),
                _exec_result(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                    action="s3:PutBucketLifecycleConfiguration",
                ),
            )

        assert result.verified is True
        assert "user-rule" in result.details["other_rule_ids_preserved"]

    @pytest.mark.asyncio
    async def test_access_denied(self, verifier, mock_session):
        mock_s3 = MagicMock()
        mock_s3.get_bucket_lifecycle_configuration.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Denied"}},
            "GetBucketLifecycleConfiguration",
        )

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_s3),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                ),
                _exec_result(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                    action="s3:PutBucketLifecycleConfiguration",
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.ACCESS_DENIED

    @pytest.mark.asyncio
    async def test_no_lifecycle_configuration(self, verifier, mock_session):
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

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_s3),
        ):
            result = await verifier.verify(
                mock_session,
                _make_request(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                ),
                _exec_result(
                    rule_id="s3_lifecycle_opportunity",
                    resource_id="my-bucket",
                    resource_type="s3:bucket",
                    action="s3:PutBucketLifecycleConfiguration",
                ),
            )

        assert result.verified is False
        assert result.status == VerificationStatus.FAILED


# ---------------------------------------------------------------------------
# Integration guards
# ---------------------------------------------------------------------------


class TestVerificationGuards:
    @pytest.mark.asyncio
    async def test_dry_run_skips_verification(self, verifier, mock_session):
        result = await verifier.verify(
            mock_session,
            _make_request(),
            _exec_result(dry_run=True),
        )
        assert result.status == VerificationStatus.SKIPPED
        assert result.verified is True

    @pytest.mark.asyncio
    async def test_idempotent_no_op(self, verifier, mock_session):
        result = await verifier.verify(
            mock_session,
            _make_request(),
            _exec_result(action="idempotent_no_op", dry_run=False),
        )
        assert result.status == VerificationStatus.IDEMPOTENT
        assert result.verified is True

    @pytest.mark.asyncio
    @patch("app.services.execution.verification.ExecutionVerificationService")
    async def test_execution_service_marks_failed_on_verification_failure(
        self,
        mock_ver_cls,
        mock_session,
    ):
        from app.services.execution.service import ExecutionService
        from app.services.execution.validation import ValidationResult

        mock_ver_cls.return_value.verify = AsyncMock(
            return_value=MagicMock(
                verified=False,
                status=VerificationStatus.TIMEOUT,
                message="Timed out",
                error="verification_timeout",
                to_dict=lambda: {"verified": False, "status": "timeout"},
            )
        )

        req = _make_request(rule_id="ec2_idle_underutilized")
        svc = ExecutionService(mock_session, dry_run=False)

        with (
            patch(
                "app.services.execution.validation.ExecutionValidationService.validate",
                new=AsyncMock(return_value=ValidationResult(valid=True, details={})),
            ),
            patch.object(svc, "get_executor") as mock_get_exec,
        ):
            mock_executor = MagicMock()
            mock_executor.execute = AsyncMock(
                return_value=_exec_result(dry_run=False),
            )
            mock_get_exec.return_value = mock_executor

            result = await svc.execute(req)

        assert result.success is False
        assert "verification" in result.details
        mock_executor.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_verification_never_calls_mutations(self, verifier, mock_session):
        mock_ec2 = MagicMock()
        mock_ec2.describe_instances.return_value = {
            "Reservations": [{"Instances": [{"State": {"Name": "stopped"}}]}]
        }

        with patch(
            "app.services.execution.verification.get_aws_client",
            new=AsyncMock(return_value=mock_ec2),
        ):
            await verifier.verify(
                mock_session,
                _make_request(),
                _exec_result(),
            )

        mock_ec2.describe_instances.assert_called()
        for method in ("stop_instances", "delete_volume", "modify_volume", "create_snapshot"):
            assert not getattr(mock_ec2, method).called
