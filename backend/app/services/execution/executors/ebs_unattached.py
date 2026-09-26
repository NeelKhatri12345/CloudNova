"""
Executor for rule: ebs_unattached

Dry-run action: delete the unattached EBS volume (after snapshot).
Live action: create snapshot first, then delete the volume.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from app.core.config import get_settings
from app.services.execution.base import OptimizationExecutor, get_aws_client
from app.services.execution.result import ExecutionResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.approval_request import ApprovalRequest


class EBSUnattachedExecutor(OptimizationExecutor):
    rule_id = "ebs_unattached"

    async def execute(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        *,
        dry_run: bool = True,
    ) -> ExecutionResult:
        settings = get_settings()
        is_dry_run = dry_run or not settings.ENABLE_AWS_MUTATIONS

        evidence = request.evidence or {}
        size_gb = evidence.get("size_gb", "unknown")
        volume_type = evidence.get("volume_type", "unknown")
        az = evidence.get("availability_zone", "unknown")
        action = "ec2:DeleteVolume"

        if is_dry_run:
            note = ""
            if not dry_run and not settings.ENABLE_AWS_MUTATIONS:
                note = (
                    " (Note: Live execution was requested but is disabled by "
                    "ENABLE_AWS_MUTATIONS=false settings)"
                )

            message = (
                f"[DRY RUN] Would snapshot and delete unattached EBS volume "
                f"'{request.resource_id}' ({volume_type}, {size_gb} GiB, AZ: {az}) "
                f"in region '{request.region}'. No API call was made.{note}"
            )

            return ExecutionResult(
                success=True,
                dry_run=True,
                action=action,
                rule_id=self.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=message,
                details={
                    "volume_id": request.resource_id,
                    "volume_type": volume_type,
                    "size_gb": size_gb,
                    "availability_zone": az,
                    "would_call_sequence": [
                        "ec2:CreateSnapshot (pre-deletion backup)",
                        "ec2:DeleteVolume",
                    ],
                    "dry_run_note": ("A snapshot would be created before deletion."),
                },
            )

        # Real AWS live mutation execution
        snapshot_id = None
        volume_deleted = False
        try:
            client = await get_aws_client(session, request, "ec2")

            # 1. Create backup snapshot
            snapshot_resp = client.create_snapshot(
                VolumeId=request.resource_id,
                Description=f"CloudNova backup of unattached volume {request.resource_id}",
            )
            snapshot_id = snapshot_resp.get("SnapshotId")
            if not snapshot_id:
                raise RuntimeError("Failed to obtain SnapshotId from AWS create_snapshot response")

            # 2. Deletion step (only if snapshot succeeded)
            delete_resp = client.delete_volume(VolumeId=request.resource_id)
            volume_deleted = True

            message = (
                f"Successfully created snapshot '{snapshot_id}' and deleted EBS volume "
                f"'{request.resource_id}' in region '{request.region}'."
            )

            return ExecutionResult(
                success=True,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=message,
                details={
                    "snapshot_id": snapshot_id,
                    "volume_deleted": volume_deleted,
                    "snapshot_request_id": snapshot_resp.get("ResponseMetadata", {}).get(
                        "RequestId"
                    ),
                    "delete_request_id": delete_resp.get("ResponseMetadata", {}).get("RequestId"),
                },
            )
        except Exception as exc:
            return ExecutionResult(
                success=False,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=f"Failed to snapshot/delete EBS volume '{request.resource_id}': {exc}",
                error=str(exc),
                details={
                    "snapshot_id": snapshot_id,
                    "volume_deleted": volume_deleted,
                },
            )
