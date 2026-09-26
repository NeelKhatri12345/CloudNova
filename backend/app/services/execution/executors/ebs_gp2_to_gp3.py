"""
Executor for rule: ebs_gp2_to_gp3

Dry-run action: modify EBS volume type from gp2 → gp3.
Live action: modify EBS volume type from gp2 → gp3.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from app.core.config import get_settings
from app.services.execution.base import OptimizationExecutor, get_aws_client
from app.services.execution.result import ExecutionResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.approval_request import ApprovalRequest


class EBSGp2ToGp3Executor(OptimizationExecutor):
    rule_id = "ebs_gp2_to_gp3"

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
        current_type = evidence.get("volume_type", "gp2")
        iops = evidence.get("iops", "unknown")
        action = "ec2:ModifyVolume"

        if is_dry_run:
            note = ""
            if not dry_run and not settings.ENABLE_AWS_MUTATIONS:
                note = (
                    " (Note: Live execution was requested but is disabled by "
                    "ENABLE_AWS_MUTATIONS=false settings)"
                )

            message = (
                f"[DRY RUN] Would modify EBS volume '{request.resource_id}' "
                f"from {current_type} → gp3 "
                f"({size_gb} GiB, current IOPS: {iops}) "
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
                    "current_volume_type": current_type,
                    "target_volume_type": "gp3",
                    "size_gb": size_gb,
                    "current_iops": iops,
                    "would_call": action,
                    "dry_run_note": (
                        "ModifyVolume would modify the volume type in live execution."
                    ),
                },
            )

        # Real AWS live mutation execution
        try:
            client = await get_aws_client(session, request, "ec2")
            response = client.modify_volume(VolumeId=request.resource_id, VolumeType="gp3")

            mod_store = response.get("VolumeModification", {})
            target_type = mod_store.get("TargetVolumeType", "gp3")
            mod_state = mod_store.get("ModificationState", "modifying")

            message = (
                f"Successfully initiated gp2 to gp3 migration for EBS volume "
                f"'{request.resource_id}' in region '{request.region}' "
                f"(Target: '{target_type}', State: '{mod_state}')."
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
                    "volume_id": request.resource_id,
                    "target_volume_type": target_type,
                    "modification_state": mod_state,
                    "request_id": response.get("ResponseMetadata", {}).get("RequestId"),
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
                message=f"Failed to modify EBS volume type for '{request.resource_id}': {exc}",
                error=str(exc),
                details={
                    "volume_id": request.resource_id,
                },
            )
