"""
Executor for rule: elastic_ip_unassociated

Action: Release the unassociated Elastic IP address.

Safety:
- Re-validates that the EIP is still unassociated before releasing.
- Idempotent: if already released, returns success.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.execution.base import OptimizationExecutor, get_aws_client
from app.services.execution.result import ExecutionResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.approval_request import ApprovalRequest

logger = get_logger(__name__)


class EIPReleaseExecutor(OptimizationExecutor):
    rule_id = "elastic_ip_unassociated"

    async def execute(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        *,
        dry_run: bool = True,
    ) -> ExecutionResult:
        settings = get_settings()
        is_dry_run = dry_run or not settings.ENABLE_AWS_MUTATIONS
        action = "ec2:ReleaseAddress"
        allocation_id = request.resource_id
        public_ip = (request.evidence or {}).get("public_ip", allocation_id)

        if is_dry_run:
            note = ""
            if not dry_run and not settings.ENABLE_AWS_MUTATIONS:
                note = " (Note: Live execution disabled by ENABLE_AWS_MUTATIONS=false)"
            return ExecutionResult(
                success=True,
                dry_run=True,
                action=action,
                rule_id=self.rule_id,
                resource_id=allocation_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"[DRY RUN] Would release Elastic IP '{public_ip}' "
                    f"(allocation ID: {allocation_id}) in region '{request.region}'. "
                    f"No API call was made.{note}"
                ),
                details={
                    "allocation_id": allocation_id,
                    "public_ip": public_ip,
                    "region": request.region,
                    "dry_run": True,
                },
            )

        # Live execution
        client = await get_aws_client(session, request, "ec2")
        try:
            # Re-validate: confirm still unassociated
            resp = client.describe_addresses(AllocationIds=[allocation_id])
            addresses = resp.get("Addresses", [])
            if not addresses:
                return ExecutionResult(
                    success=True,
                    dry_run=False,
                    action=action,
                    rule_id=self.rule_id,
                    resource_id=allocation_id,
                    resource_type=request.resource_type,
                    region=request.region,
                    message=f"Elastic IP {allocation_id} no longer exists (already released).",
                    details={"allocation_id": allocation_id, "already_released": True},
                )

            address = addresses[0]
            if address.get("AssociationId") or address.get("InstanceId"):
                return ExecutionResult(
                    success=False,
                    dry_run=False,
                    action=action,
                    rule_id=self.rule_id,
                    resource_id=allocation_id,
                    resource_type=request.resource_type,
                    region=request.region,
                    message=(
                        f"Safety check failed: Elastic IP {allocation_id} "
                        "is now associated with a resource. Execution aborted."
                    ),
                    details={
                        "allocation_id": allocation_id,
                        "association_id": address.get("AssociationId"),
                        "instance_id": address.get("InstanceId"),
                        "abort_reason": "eip_now_associated",
                    },
                )

            client.release_address(AllocationId=allocation_id)
            logger.info(
                "[eip-release] Released EIP %s (IP: %s) in %s for account %s",
                allocation_id,
                public_ip,
                request.region,
                request.aws_account_id,
            )
            return ExecutionResult(
                success=True,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=allocation_id,
                resource_type=request.resource_type,
                region=request.region,
                message=f"Successfully released Elastic IP {public_ip} ({allocation_id}).",
                details={
                    "allocation_id": allocation_id,
                    "public_ip": public_ip,
                    "region": request.region,
                },
            )
        except Exception as exc:
            from app.services.execution.service import normalize_aws_error

            err = normalize_aws_error(exc)
            return ExecutionResult(
                success=False,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=allocation_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"Failed to release Elastic IP {allocation_id}: "
                    f"{err.get('message', str(exc))}"
                ),
                details=err,
            )
