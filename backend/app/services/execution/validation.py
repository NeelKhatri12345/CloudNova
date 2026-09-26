"""
ExecutionValidationService — performs pre-execution safety and validation checks.

Verifies:
1. Account exists and is active.
2. Ownership: account belongs to the user (requester or approver).
3. Resource exists in inventory and region/type are consistent.
4. Rule-specific state validation (e.g. EC2 must be running, EBS must be gp2).
5. Defines expected IAM permissions for mutations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approval_request import ApprovalRequest
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.inventory_repository import CloudResourceRepository


class ValidationResult(BaseModel):
    """Normalized result of the pre-execution validation checks."""

    valid: bool = Field(description="True if all validation checks passed.")
    reason: Optional[str] = Field(
        default=None, description="Clear description of the failure reason if valid=False."
    )
    details: Dict[str, Any] = Field(
        default_factory=dict, description="Additional context, including required IAM permissions."
    )


# Mapping of rules to their required AWS mutation permissions
REQUIRED_PERMISSIONS: Dict[str, List[str]] = {
    "ec2_idle_underutilized": ["ec2:StopInstances"],
    "ebs_unattached": ["ec2:CreateSnapshot", "ec2:DeleteVolume"],
    "ebs_gp2_to_gp3": ["ec2:ModifyVolume"],
    "s3_lifecycle_opportunity": ["s3:PutLifecycleConfiguration"],
    "elastic_ip_unassociated": ["ec2:DescribeAddresses", "ec2:ReleaseAddress"],
    "cloudwatch_log_retention_not_set": ["logs:DescribeLogGroups", "logs:PutRetentionPolicy"],
}


class ExecutionValidationService:
    """Pre-execution validation service. Enforces safety and data integrity gates."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.account_repo = AWSAccountRepository(session)
        self.resource_repo = CloudResourceRepository(session)

    async def validate(
        self,
        request: ApprovalRequest,
        *,
        user_id: Optional[int] = None,
    ) -> ValidationResult:
        """Validate that the request's resource and account are still valid and active.

        Parameters
        ----------
        request:
            The ApprovalRequest to validate.
        user_id:
            Optional authenticated user ID to check ownership boundaries.
            If not provided, falls back to request.approver_id or request.requester_id.
        """
        # 1. Fetch AWS account and check existence and active status
        account = await self.account_repo.get_by_id(request.aws_account_id)
        if not account:
            return ValidationResult(
                valid=False,
                reason="AWS account not found",
                details={"aws_account_id": request.aws_account_id},
            )

        if not account.is_active:
            return ValidationResult(
                valid=False,
                reason="AWS account is inactive",
                details={"aws_account_id": request.aws_account_id},
            )

        # 2. Verify ownership
        target_user_id = user_id or request.approver_id or request.requester_id
        if target_user_id is not None and account.user_id != target_user_id:
            return ValidationResult(
                valid=False,
                reason="Access denied: AWS account does not belong to the user",
                details={"account_user_id": account.user_id, "target_user_id": target_user_id},
            )

        # 3. Verify rule support
        permissions = REQUIRED_PERMISSIONS.get(request.rule_id, [])
        if request.rule_id not in REQUIRED_PERMISSIONS:
            return ValidationResult(
                valid=False,
                reason=f"Unsupported rule_id: '{request.rule_id}'",
                details={"required_permissions": []},
            )

        # 4. Fetch the resource from unified inventory
        resource = await self.resource_repo.get_by_resource_id(
            aws_account_db_id=request.aws_account_id,
            resource_id=request.resource_id,
            resource_type=request.resource_type,
        )
        if not resource:
            # Idempotency: if we want to delete an unattached EBS volume, and it is already
            # deleted (missing from inventory), the goal is already achieved!
            if request.rule_id == "ebs_unattached":
                return ValidationResult(
                    valid=True,
                    reason="EBS volume is already deleted or not found in inventory",
                    details={
                        "already_completed": True,
                        "required_permissions": permissions,
                        "resource_id": request.resource_id,
                    },
                )
            return ValidationResult(
                valid=False,
                reason="Resource not found in inventory",
                details={
                    "resource_id": request.resource_id,
                    "resource_type": request.resource_type,
                    "aws_account_id": request.aws_account_id,
                    "required_permissions": permissions,
                },
            )

        # 5. Check region and type consistency
        if resource.region != request.region:
            return ValidationResult(
                valid=False,
                reason=(
                    f"Region mismatch: request specified '{request.region}' "
                    f"but resource is in '{resource.region}'"
                ),
                details={
                    "request_region": request.region,
                    "resource_region": resource.region,
                    "required_permissions": permissions,
                },
            )

        if resource.resource_type != request.resource_type:
            return ValidationResult(
                valid=False,
                reason=(
                    f"Resource type mismatch: request specified "
                    f"'{request.resource_type}' but resource is "
                    f"'{resource.resource_type}'"
                ),
                details={
                    "request_resource_type": request.resource_type,
                    "resource_resource_type": resource.resource_type,
                    "required_permissions": permissions,
                },
            )

        # 6. Rule-specific expected state validations and idempotency checks
        metadata = resource.resource_metadata or {}
        status = (resource.status or "").lower()

        if request.rule_id == "ec2_idle_underutilized":
            if status in {"stopped", "stopping", "terminated", "shutting-down"}:
                return ValidationResult(
                    valid=True,
                    reason=f"EC2 instance is already in state '{resource.status}'",
                    details={
                        "already_completed": True,
                        "current_status": resource.status,
                        "required_permissions": permissions,
                    },
                )
            if status != "running":
                return ValidationResult(
                    valid=False,
                    reason=(
                        f"Resource is not in expected state 'running' "
                        f"(current status: '{resource.status}')"
                    ),
                    details={
                        "current_status": resource.status,
                        "expected_status": "running",
                        "required_permissions": permissions,
                    },
                )

        elif request.rule_id == "ebs_unattached":
            attached_to = metadata.get("attached_to")
            is_unattached = False
            if status == "available":
                is_unattached = True
            elif attached_to is None and status in {"available", "creating", ""}:
                is_unattached = True

            if not is_unattached:
                return ValidationResult(
                    valid=False,
                    reason=(
                        f"Resource is not unattached (status: '{resource.status}', "
                        f"attached_to: {attached_to})"
                    ),
                    details={
                        "current_status": resource.status,
                        "attached_to": attached_to,
                        "required_permissions": permissions,
                    },
                )

        elif request.rule_id == "ebs_gp2_to_gp3":
            volume_type = (metadata.get("volume_type") or "").lower()
            if volume_type == "gp3":
                return ValidationResult(
                    valid=True,
                    reason="EBS volume is already type 'gp3'",
                    details={
                        "already_completed": True,
                        "volume_type": "gp3",
                        "required_permissions": permissions,
                    },
                )
            if volume_type != "gp2":
                return ValidationResult(
                    valid=False,
                    reason=(
                        "Resource volume type is not 'gp2' "
                        f"(current volume type: '{metadata.get('volume_type')}')"
                    ),
                    details={
                        "current_volume_type": metadata.get("volume_type"),
                        "required_permissions": permissions,
                    },
                )

        elif request.rule_id == "s3_lifecycle_opportunity":
            has_rules = metadata.get("has_lifecycle_rules")
            rule_count = metadata.get("lifecycle_rule_count")
            lifecycle_status = metadata.get("lifecycle_status")
            has_cloudnova = metadata.get("has_cloudnova_rule") is True

            if has_cloudnova:
                return ValidationResult(
                    valid=True,
                    reason=(
                        "S3 lifecycle configuration already has the "
                        "cloudnova-auto-transition rule applied"
                    ),
                    details={
                        "already_completed": True,
                        "required_permissions": permissions,
                        "bucket_name": request.resource_id,
                    },
                )

            is_stale = False
            if has_rules is True:
                is_stale = True
            elif rule_count is not None and int(rule_count) > 0:
                is_stale = True
            elif (
                isinstance(lifecycle_status, str)
                and lifecycle_status.lower() != "none"
                and lifecycle_status != ""
            ):
                is_stale = True

            if is_stale:
                return ValidationResult(
                    valid=False,
                    reason="Resource already has active S3 lifecycle configuration",
                    details={
                        "has_lifecycle_rules": has_rules,
                        "lifecycle_rule_count": rule_count,
                        "lifecycle_status": lifecycle_status,
                        "required_permissions": permissions,
                    },
                )

        return ValidationResult(
            valid=True,
            reason="Validation succeeded",
            details={
                "required_permissions": permissions,
                "current_status": resource.status,
                "resource_metadata": metadata,
            },
        )
