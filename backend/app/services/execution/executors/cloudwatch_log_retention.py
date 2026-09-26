"""
Executor for rule: cloudwatch_log_retention_not_set

Action: Apply a retention policy to a CloudWatch log group.

Safety:
- Only applies to log groups with NO retention policy (Never Expire).
- Re-validates before applying.
- Does NOT delete any log data.
- Uses logs:PutRetentionPolicy (non-destructive configuration change).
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

# Default retention applied when CloudNova sets the policy (in days)
DEFAULT_RETENTION_DAYS = 90


class CloudWatchLogRetentionExecutor(OptimizationExecutor):
    rule_id = "cloudwatch_log_retention_not_set"

    async def execute(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        *,
        dry_run: bool = True,
    ) -> ExecutionResult:
        settings = get_settings()
        is_dry_run = dry_run or not settings.ENABLE_AWS_MUTATIONS
        action = "logs:PutRetentionPolicy"
        log_group_name = request.resource_id
        retention_days = DEFAULT_RETENTION_DAYS

        if is_dry_run:
            note = ""
            if not dry_run and not settings.ENABLE_AWS_MUTATIONS:
                note = " (Note: Live execution disabled by ENABLE_AWS_MUTATIONS=false)"
            return ExecutionResult(
                success=True,
                dry_run=True,
                action=action,
                rule_id=self.rule_id,
                resource_id=log_group_name,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"[DRY RUN] Would set {retention_days}-day retention policy on "
                    f"log group '{log_group_name}' in region '{request.region}'. "
                    f"No API call was made.{note}"
                ),
                details={
                    "log_group_name": log_group_name,
                    "retention_days": retention_days,
                    "region": request.region,
                    "dry_run": True,
                },
            )

        # Live execution
        client = await get_aws_client(session, request, "logs")
        try:
            # Re-validate: confirm the log group still has no retention policy
            resp = client.describe_log_groups(logGroupNamePrefix=log_group_name)
            groups = resp.get("logGroups", [])
            matching = [g for g in groups if g.get("logGroupName") == log_group_name]

            if not matching:
                return ExecutionResult(
                    success=False,
                    dry_run=False,
                    action=action,
                    rule_id=self.rule_id,
                    resource_id=log_group_name,
                    resource_type=request.resource_type,
                    region=request.region,
                    message=f"Log group '{log_group_name}' not found. May have been deleted.",
                    details={
                        "log_group_name": log_group_name,
                        "abort_reason": "log_group_not_found",
                    },
                )

            group = matching[0]
            existing_retention = group.get("retentionInDays")
            if existing_retention is not None:
                return ExecutionResult(
                    success=True,
                    dry_run=False,
                    action=action,
                    rule_id=self.rule_id,
                    resource_id=log_group_name,
                    resource_type=request.resource_type,
                    region=request.region,
                    message=(
                        f"Log group '{log_group_name}' already has a {existing_retention}-day "
                        "retention policy. No change needed (idempotent)."
                    ),
                    details={
                        "log_group_name": log_group_name,
                        "existing_retention_days": existing_retention,
                        "already_configured": True,
                    },
                )

            client.put_retention_policy(
                logGroupName=log_group_name,
                retentionInDays=retention_days,
            )

            logger.info(
                "[cw-log-retention] Set %d-day retention on '%s' in %s for account %s",
                retention_days,
                log_group_name,
                request.region,
                request.aws_account_id,
            )

            return ExecutionResult(
                success=True,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=log_group_name,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"Successfully set {retention_days}-day retention policy on "
                    f"log group '{log_group_name}'."
                ),
                details={
                    "log_group_name": log_group_name,
                    "retention_days_applied": retention_days,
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
                resource_id=log_group_name,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"Failed to set retention on '{log_group_name}': "
                    f"{err.get('message', str(exc))}"
                ),
                details=err,
            )
