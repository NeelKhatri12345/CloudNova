"""
Executor for rule: ec2_idle_underutilized

Dry-run action: stop the EC2 instance.
Live action: stop the EC2 instance.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from app.core.config import get_settings
from app.services.execution.base import OptimizationExecutor, get_aws_client
from app.services.execution.result import ExecutionResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.approval_request import ApprovalRequest


class EC2IdleExecutor(OptimizationExecutor):
    rule_id = "ec2_idle_underutilized"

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
        instance_type = evidence.get("instance_type", "unknown")
        avg_cpu = evidence.get("average_cpu_percent", "unknown")
        action = "ec2:StopInstances"

        if is_dry_run:
            # Dry-run or disabled live mutations mode
            note = ""
            if not dry_run and not settings.ENABLE_AWS_MUTATIONS:
                note = (
                    " (Note: Live execution was requested but is disabled by "
                    "ENABLE_AWS_MUTATIONS=false settings)"
                )

            message = (
                f"[DRY RUN] Would stop EC2 instance '{request.resource_id}' "
                f"(type: {instance_type}, avg CPU: {avg_cpu}%) "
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
                    "instance_id": request.resource_id,
                    "instance_type": instance_type,
                    "average_cpu_percent": avg_cpu,
                    "would_call": action,
                    "dry_run_note": ("StopInstances would be called in live execution if enabled."),
                },
            )

        # Real AWS live mutation execution
        try:
            client = await get_aws_client(session, request, "ec2")
            response = client.stop_instances(InstanceIds=[request.resource_id])

            stopping_instances = response.get("StoppingInstances", [])
            state_info = stopping_instances[0] if stopping_instances else {}
            current_state = state_info.get("CurrentState", {}).get("Name", "unknown")
            previous_state = state_info.get("PreviousState", {}).get("Name", "unknown")

            message = (
                f"Successfully stopped EC2 instance '{request.resource_id}' "
                f"in region '{request.region}' "
                f"(Current state: '{current_state}', Previous state: '{previous_state}')."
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
                    "instance_id": request.resource_id,
                    "current_state": current_state,
                    "previous_state": previous_state,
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
                message=f"Failed to execute EC2 stop instance mutation: {exc}",
                error=str(exc),
                details={
                    "instance_id": request.resource_id,
                },
            )
