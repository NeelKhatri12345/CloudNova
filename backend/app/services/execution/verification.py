"""
Post-execution verification — confirm AWS resources reached intended final state.

Verification runs after a successful live mutation. It uses read-only AWS APIs
with bounded polling and never issues further mutations.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, Optional

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.models.approval_request import ApprovalRequest
from app.services.execution.base import get_aws_client
from app.services.execution.executors.s3_lifecycle import (
    CLOUDNOVA_LIFECYCLE_RULE_ID,
    S3LifecycleExecutor,
)
from app.services.execution.result import ExecutionResult

logger = get_logger(__name__)

# Centralized polling configuration (seconds).
POLL_INTERVAL_SECONDS = 5.0
DEFAULT_VERIFICATION_TIMEOUT_SECONDS = 120.0
EBS_SNAPSHOT_VERIFICATION_TIMEOUT_SECONDS = 300.0
EBS_VOLUME_DELETE_TIMEOUT_SECONDS = 180.0


class VerificationStatus(str, Enum):
    """Outcome of post-execution verification."""

    VERIFIED = "verified"
    IDEMPOTENT = "idempotent"
    SKIPPED = "skipped"
    TIMEOUT = "timeout"
    FAILED = "failed"
    ACCESS_DENIED = "access_denied"
    THROTTLING = "throttling"


class VerificationResult(BaseModel):
    """Result of verifying that a mutation reached its intended AWS state."""

    verified: bool = Field(description="True when the intended final state is confirmed.")
    status: VerificationStatus
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    verified_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(),
    )

    def to_dict(self) -> Dict[str, Any]:
        data = self.model_dump()
        data["status"] = self.status.value
        return data


def _aws_error_result(exc: Exception, *, context: str) -> VerificationResult:
    from app.services.execution.service import normalize_aws_error

    normalized = normalize_aws_error(exc)
    code = normalized["error_code"]
    if code == "AccessDenied":
        status = VerificationStatus.ACCESS_DENIED
    elif code == "Throttling":
        status = VerificationStatus.THROTTLING
    else:
        status = VerificationStatus.FAILED
    return VerificationResult(
        verified=False,
        status=status,
        message=f"{context}: {normalized['error_message']}",
        error=normalized["error_message"],
        details={"error_code": code},
    )


async def _poll_until(
    check: Callable[[], Optional[str]],
    *,
    success_states: frozenset[str],
    timeout_seconds: float,
    interval_seconds: float = POLL_INTERVAL_SECONDS,
    pending_states: Optional[frozenset[str]] = None,
) -> tuple[bool, Optional[str], str]:
    """Poll *check* until a terminal state or timeout.

    Returns (success, final_state, outcome) where outcome is 'success', 'failed', or 'timeout'.
    """
    pending = pending_states or frozenset()
    deadline = time.monotonic() + timeout_seconds
    last_state: Optional[str] = None

    while True:
        try:
            state = await run_blocking(check)
        except Exception as exc:
            raise exc

        last_state = state
        if state in success_states:
            return True, state, "success"
        if state is not None and state not in pending and state not in success_states:
            return False, state, "failed"

        if time.monotonic() >= deadline:
            return False, last_state, "timeout"

        await asyncio.sleep(interval_seconds)


class ExecutionVerificationService:
    """Verify post-mutation AWS state for supported optimization rules."""

    async def verify(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        exec_result: ExecutionResult,
    ) -> VerificationResult:
        if exec_result.dry_run:
            return VerificationResult(
                verified=True,
                status=VerificationStatus.SKIPPED,
                message="Dry-run execution: post-execution verification skipped.",
                details={"reason": "dry_run"},
            )

        if exec_result.action == "idempotent_no_op":
            return VerificationResult(
                verified=True,
                status=VerificationStatus.IDEMPOTENT,
                message="Resource was already in the target state before execution.",
                details=exec_result.details,
            )

        if not exec_result.success:
            return VerificationResult(
                verified=True,
                status=VerificationStatus.SKIPPED,
                message="Mutation failed; verification skipped.",
                details={"reason": "mutation_failed"},
            )

        try:
            if request.rule_id == "ec2_idle_underutilized":
                return await self._verify_ec2_idle(session, request, exec_result)
            if request.rule_id == "ebs_unattached":
                return await self._verify_ebs_unattached(session, request, exec_result)
            if request.rule_id == "ebs_gp2_to_gp3":
                return await self._verify_ebs_gp2_to_gp3(session, request, exec_result)
            if request.rule_id == "s3_lifecycle_opportunity":
                return await self._verify_s3_lifecycle(session, request, exec_result)
        except Exception as exc:
            logger.exception(
                "Verification failed unexpectedly for rule %s resource %s",
                request.rule_id,
                request.resource_id,
            )
            return _aws_error_result(exc, context="Unexpected verification error")

        return VerificationResult(
            verified=False,
            status=VerificationStatus.FAILED,
            message=f"No verifier registered for rule '{request.rule_id}'.",
            error=f"Unsupported rule_id: {request.rule_id}",
        )

    async def _verify_ec2_idle(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        exec_result: ExecutionResult,
    ) -> VerificationResult:
        client = await get_aws_client(session, request, "ec2")
        instance_id = request.resource_id

        def read_state() -> Optional[str]:
            resp = client.describe_instances(InstanceIds=[instance_id])
            reservations = resp.get("Reservations", [])
            if not reservations or not reservations[0].get("Instances"):
                return "not_found"
            return reservations[0]["Instances"][0].get("State", {}).get("Name")

        try:
            initial = await run_blocking(read_state)
        except Exception as exc:
            return _aws_error_result(exc, context="EC2 state check failed")

        if initial == "stopped":
            return VerificationResult(
                verified=True,
                status=VerificationStatus.IDEMPOTENT,
                message=f"EC2 instance '{instance_id}' is already stopped.",
                details={"instance_state": initial},
            )

        try:
            ok, final_state, outcome = await _poll_until(
                read_state,
                success_states=frozenset({"stopped"}),
                pending_states=frozenset({"stopping", "pending"}),
                timeout_seconds=DEFAULT_VERIFICATION_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            return _aws_error_result(exc, context="EC2 state polling failed")

        if ok:
            return VerificationResult(
                verified=True,
                status=VerificationStatus.VERIFIED,
                message=f"EC2 instance '{instance_id}' reached state 'stopped'.",
                details={
                    "instance_state": final_state,
                    "previous_execution_state": exec_result.details.get("current_state"),
                },
            )

        if outcome == "timeout":
            return VerificationResult(
                verified=False,
                status=VerificationStatus.TIMEOUT,
                message=(
                    f"EC2 instance '{instance_id}' did not reach 'stopped' within "
                    f"{int(DEFAULT_VERIFICATION_TIMEOUT_SECONDS)}s (last state: {final_state})."
                ),
                error="verification_timeout",
                details={"instance_state": final_state, "outcome": outcome},
            )

        return VerificationResult(
            verified=False,
            status=VerificationStatus.FAILED,
            message=f"EC2 instance '{instance_id}' reached unexpected state '{final_state}'.",
            error=f"unexpected_state:{final_state}",
            details={"instance_state": final_state},
        )

    async def _verify_ebs_unattached(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        exec_result: ExecutionResult,
    ) -> VerificationResult:
        client = await get_aws_client(session, request, "ec2")
        volume_id = request.resource_id
        snapshot_id = exec_result.details.get("snapshot_id")

        if not snapshot_id:
            return VerificationResult(
                verified=False,
                status=VerificationStatus.FAILED,
                message="Cannot verify EBS deletion without snapshot_id from execution result.",
                error="missing_snapshot_id",
            )

        def read_snapshot_state() -> Optional[str]:
            resp = client.describe_snapshots(SnapshotIds=[snapshot_id])
            snapshots = resp.get("Snapshots", [])
            if not snapshots:
                return "not_found"
            return snapshots[0].get("State")

        def read_volume_state() -> Optional[str]:
            try:
                resp = client.describe_volumes(VolumeIds=[volume_id])
                volumes = resp.get("Volumes", [])
                if not volumes:
                    return "gone"
                return volumes[0].get("State", "unknown")
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in {"InvalidVolume.NotFound", "InvalidVolumeID.NotFound"}:
                    return "gone"
                raise

        # 1. Verify snapshot reaches completed
        try:
            snap_ok, snap_state, snap_outcome = await _poll_until(
                read_snapshot_state,
                success_states=frozenset({"completed"}),
                pending_states=frozenset({"pending", "in-progress", "in_progress"}),
                timeout_seconds=EBS_SNAPSHOT_VERIFICATION_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            return _aws_error_result(exc, context="EBS snapshot verification failed")

        if not snap_ok:
            status = (
                VerificationStatus.TIMEOUT
                if snap_outcome == "timeout"
                else VerificationStatus.FAILED
            )
            return VerificationResult(
                verified=False,
                status=status,
                message=(
                    f"Snapshot '{snapshot_id}' did not reach 'completed' "
                    f"(last state: {snap_state})."
                ),
                error="snapshot_verification_failed",
                details={"snapshot_id": snapshot_id, "snapshot_state": snap_state},
            )

        # 2. Verify volume is gone (deletion is asynchronous)
        try:
            vol_ok, vol_state, vol_outcome = await _poll_until(
                read_volume_state,
                success_states=frozenset({"gone"}),
                pending_states=frozenset({"deleting", "available", "in-use"}),
                timeout_seconds=EBS_VOLUME_DELETE_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            return _aws_error_result(exc, context="EBS volume deletion verification failed")

        details = {
            "snapshot_id": snapshot_id,
            "snapshot_state": snap_state,
            "volume_state": vol_state,
        }

        if vol_ok:
            return VerificationResult(
                verified=True,
                status=VerificationStatus.VERIFIED,
                message=(
                    f"Snapshot '{snapshot_id}' completed and volume '{volume_id}' "
                    "is no longer present."
                ),
                details=details,
            )

        if vol_outcome == "timeout":
            return VerificationResult(
                verified=False,
                status=VerificationStatus.TIMEOUT,
                message=(
                    f"Volume '{volume_id}' deletion could not be confirmed within "
                    f"{int(EBS_VOLUME_DELETE_TIMEOUT_SECONDS)}s (last state: {vol_state})."
                ),
                error="volume_deletion_timeout",
                details=details,
            )

        return VerificationResult(
            verified=False,
            status=VerificationStatus.FAILED,
            message=f"Volume '{volume_id}' is still present (state: {vol_state}).",
            error="volume_still_present",
            details=details,
        )

    async def _verify_ebs_gp2_to_gp3(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        exec_result: ExecutionResult,
    ) -> VerificationResult:
        client = await get_aws_client(session, request, "ec2")
        volume_id = request.resource_id

        def read_volume_type() -> Optional[str]:
            resp = client.describe_volumes(VolumeIds=[volume_id])
            volumes = resp.get("Volumes", [])
            if not volumes:
                return "not_found"
            return volumes[0].get("VolumeType", "").lower()

        def read_modification_state() -> Optional[str]:
            vol_type = read_volume_type()
            if vol_type == "gp3":
                return "completed"
            try:
                resp = client.describe_volumes_modifications(VolumeIds=[volume_id])
                mods = resp.get("VolumesModifications", [])
                if not mods:
                    return vol_type or "unknown"
                return mods[0].get("ModificationState", "modifying")
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in {"InvalidVolumeModification.NotFound", "InvalidVolume.NotFound"}:
                    return vol_type or "unknown"
                raise

        try:
            initial_type = await run_blocking(read_volume_type)
        except Exception as exc:
            return _aws_error_result(exc, context="EBS volume type check failed")

        if initial_type == "gp3":
            return VerificationResult(
                verified=True,
                status=VerificationStatus.IDEMPOTENT,
                message=f"EBS volume '{volume_id}' is already type gp3.",
                details={"volume_type": initial_type},
            )

        try:
            ok, final_state, outcome = await _poll_until(
                read_modification_state,
                success_states=frozenset({"completed"}),
                pending_states=frozenset({"modifying", "optimizing"}),
                timeout_seconds=DEFAULT_VERIFICATION_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            return _aws_error_result(exc, context="EBS modification polling failed")

        try:
            final_type = await run_blocking(read_volume_type)
        except Exception as exc:
            return _aws_error_result(exc, context="EBS final volume type check failed")

        details = {
            "modification_state": final_state,
            "volume_type": final_type,
            "target_volume_type": "gp3",
        }

        if ok and final_type == "gp3":
            return VerificationResult(
                verified=True,
                status=VerificationStatus.VERIFIED,
                message=f"EBS volume '{volume_id}' modification completed; type is gp3.",
                details=details,
            )

        if outcome == "timeout":
            return VerificationResult(
                verified=False,
                status=VerificationStatus.TIMEOUT,
                message=(
                    f"EBS volume '{volume_id}' modification did not complete within "
                    f"{int(DEFAULT_VERIFICATION_TIMEOUT_SECONDS)}s "
                    f"(modification_state={final_state}, volume_type={final_type})."
                ),
                error="modification_timeout",
                details=details,
            )

        return VerificationResult(
            verified=False,
            status=VerificationStatus.FAILED,
            message=(
                f"EBS volume '{volume_id}' modification finished but type is '{final_type}', "
                "expected 'gp3'."
            ),
            error="unexpected_volume_type",
            details=details,
        )

    async def _verify_s3_lifecycle(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        exec_result: ExecutionResult,
    ) -> VerificationResult:
        s3 = await get_aws_client(session, request, "s3")
        bucket = request.resource_id
        expected_rule = S3LifecycleExecutor._DEFAULT_POLICY_TEMPLATE["Rules"][0]

        def fetch_rules() -> list:
            try:
                resp = s3.get_bucket_lifecycle_configuration(Bucket=bucket)
                return resp.get("Rules", [])
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code == "NoSuchLifecycleConfiguration":
                    return []
                raise

        try:
            rules = await run_blocking(fetch_rules)
        except (ClientError, BotoCoreError) as exc:
            return _aws_error_result(exc, context="S3 lifecycle configuration read failed")

        cloudnova_rule = next(
            (r for r in rules if r.get("ID") == CLOUDNOVA_LIFECYCLE_RULE_ID),
            None,
        )
        other_rule_ids = [
            r.get("ID") for r in rules if r.get("ID") != CLOUDNOVA_LIFECYCLE_RULE_ID
        ]

        if cloudnova_rule is None:
            return VerificationResult(
                verified=False,
                status=VerificationStatus.FAILED,
                message=(
                    f"S3 bucket '{bucket}' does not contain the expected "
                    f"'{CLOUDNOVA_LIFECYCLE_RULE_ID}' lifecycle rule."
                ),
                error="lifecycle_rule_missing",
                details={
                    "rule_ids_present": [r.get("ID") for r in rules],
                    "expected_rule_id": CLOUDNOVA_LIFECYCLE_RULE_ID,
                },
            )

        if not _lifecycle_rule_matches(cloudnova_rule, expected_rule):
            return VerificationResult(
                verified=False,
                status=VerificationStatus.FAILED,
                message=(
                    f"S3 bucket '{bucket}' has '{CLOUDNOVA_LIFECYCLE_RULE_ID}' but "
                    "configuration does not match the intended CloudNova policy."
                ),
                error="lifecycle_rule_mismatch",
                details={
                    "expected_rule_id": CLOUDNOVA_LIFECYCLE_RULE_ID,
                    "applied_rule": cloudnova_rule,
                },
            )

        return VerificationResult(
            verified=True,
            status=VerificationStatus.VERIFIED,
            message=(
                f"S3 bucket '{bucket}' lifecycle configuration verified; "
                f"'{CLOUDNOVA_LIFECYCLE_RULE_ID}' rule is present."
            ),
            details={
                "expected_rule_id": CLOUDNOVA_LIFECYCLE_RULE_ID,
                "other_rule_ids_preserved": other_rule_ids,
                "total_rules": len(rules),
            },
        )


def _lifecycle_rule_matches(actual: dict, expected: dict) -> bool:
    """Compare key lifecycle rule fields (ID, Status, Transitions)."""
    if actual.get("ID") != expected.get("ID"):
        return False
    if (actual.get("Status") or "").lower() != (expected.get("Status") or "").lower():
        return False

    actual_transitions = sorted(
        actual.get("Transitions") or [],
        key=lambda t: (t.get("Days"), t.get("StorageClass")),
    )
    expected_transitions = sorted(
        expected.get("Transitions") or [],
        key=lambda t: (t.get("Days"), t.get("StorageClass")),
    )
    if len(actual_transitions) != len(expected_transitions):
        return False

    for act, exp in zip(actual_transitions, expected_transitions):
        if act.get("Days") != exp.get("Days"):
            return False
        if (act.get("StorageClass") or "").upper() != (exp.get("StorageClass") or "").upper():
            return False

    return True
