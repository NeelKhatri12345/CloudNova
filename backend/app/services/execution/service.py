"""
ExecutionService — selects and dispatches to the right OptimizationExecutor.

Responsibilities
────────────────
1. Maintain a registry of rule_id → executor mappings.
2. Validate the approval request before attempting execution.
3. Dispatch to the executor in dry_run mode (Phase 3 Step 1).
4. Return a normalised ExecutionResult.
5. Never raise for expected execution failures — encode them in the result.

Phase 3 Step 1 constraint: dry_run=True always.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, Optional, Type

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.approval_request import ApprovalRequest
from app.services.execution.base import OptimizationExecutor
from app.services.execution.executors import (
    EC2IdleExecutor,
    EBSGp2ToGp3Executor,
    EBSUnattachedExecutor,
    S3LifecycleExecutor,
    EIPReleaseExecutor,
    CloudWatchLogRetentionExecutor,
)
from app.services.execution.result import ExecutionResult
from app.services.execution.validation import ExecutionValidationService

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Executor registry
# Maps rule_id → executor class.  Add new executors here as rules are added.
# ---------------------------------------------------------------------------
_EXECUTOR_REGISTRY: Dict[str, Type[OptimizationExecutor]] = {
    EC2IdleExecutor.rule_id: EC2IdleExecutor,
    EBSUnattachedExecutor.rule_id: EBSUnattachedExecutor,
    EBSGp2ToGp3Executor.rule_id: EBSGp2ToGp3Executor,
    S3LifecycleExecutor.rule_id: S3LifecycleExecutor,
    EIPReleaseExecutor.rule_id: EIPReleaseExecutor,
    CloudWatchLogRetentionExecutor.rule_id: CloudWatchLogRetentionExecutor,
}


def get_supported_rule_ids() -> list[str]:
    """Return the list of rule IDs that have registered executors."""
    return list(_EXECUTOR_REGISTRY.keys())


def scrub_sensitive_data(val: str) -> str:
    """Mask AWS Account IDs, Access Keys, ARNs, and secrets to prevent leaks."""
    if not val:
        return ""
    # Scrub AWS ARNs: arn:aws:iam::123456789012:role/RoleName ->
    # arn:aws:iam::************:role/RoleName
    val = re.sub(
        r"arn:aws:([a-zA-Z0-9_-]+):([a-zA-Z0-9_-]*):(\d{12}):", r"arn:aws:\1:\2:************:", val
    )
    # Scrub AWS Access Keys: AKIA... (20 chars alphanumeric)
    val = re.sub(r"AKIA[A-Z0-9]{16}", "AKIA************", val)
    return val


def normalize_aws_error(exc: Exception) -> dict[str, Any]:
    """Parse raw AWS ClientErrors or other integration exceptions into standard format."""
    from botocore.exceptions import ClientError
    from app.integrations.aws.exceptions import (
        AWSPermissionError,
        AWSResourceNotFoundError,
        AWSServiceUnavailableError,
    )

    error_code = "UnexpectedError"
    message = str(exc)

    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        aws_code = err.get("Code", "Unknown")
        message = err.get("Message", str(exc))

        if aws_code in {"AccessDenied", "UnauthorizedOperation", "AuthFailure"}:
            error_code = "AccessDenied"
        elif "NotFound" in aws_code or aws_code in {
            "NoSuchBucket",
            "NoSuchKey",
            "ResourceNotFound",
        }:
            error_code = "ResourceNotFound"
        elif (
            "InvalidState" in aws_code
            or "IncorrectState" in aws_code
            or "IncorrectInstance" in aws_code
            or "InvalidInstanceStatus" in aws_code
        ):
            error_code = "InvalidState"
        elif aws_code in {"Throttling", "ThrottlingException", "RequestLimitExceeded", "SlowDown"}:
            error_code = "Throttling"
        else:
            error_code = aws_code

    elif isinstance(exc, AWSPermissionError):
        error_code = "AccessDenied"
    elif isinstance(exc, AWSResourceNotFoundError):
        error_code = "ResourceNotFound"
    elif isinstance(exc, AWSServiceUnavailableError):
        error_code = "Throttling"
    elif "AccessDenied" in message or "UnauthorizedOperation" in message:
        error_code = "AccessDenied"
    elif "NotFound" in message or "NoSuchBucket" in message:
        error_code = "ResourceNotFound"
    elif "IncorrectState" in message or "InvalidState" in message:
        error_code = "InvalidState"
    elif "Throttling" in message or "LimitExceeded" in message:
        error_code = "Throttling"

    safe_message = scrub_sensitive_data(message)

    return {
        "error_code": error_code,
        "error_message": safe_message,
        "raw_error": scrub_sensitive_data(str(exc)),
    }


class ExecutionService:
    """Selects and invokes the appropriate executor for an approval request.

    Parameters
    ----------
    session:
        Database session for querying inventory and accounts.
    dry_run:
        When ``True`` (default), no AWS mutation API will be called.
        Phase 3 Step 1 always uses dry_run=True.
    """

    def __init__(self, session: AsyncSession, *, dry_run: bool = True) -> None:
        self.session = session
        self.dry_run = dry_run

    def get_executor(self, rule_id: str) -> Optional[OptimizationExecutor]:
        """Return an executor instance for *rule_id*, or ``None`` if unsupported."""
        cls = _EXECUTOR_REGISTRY.get(rule_id)
        if cls is None:
            return None
        return cls()

    async def execute(self, request: ApprovalRequest) -> ExecutionResult:
        """Execute (or simulate) the approved optimization action.

        Parameters
        ----------
        request:
            An ``ApprovalRequest`` that has been approved and is currently
            in ``EXECUTING`` state.

        Returns
        -------
        ExecutionResult
            Always returned — never raises for expected execution failures.
            Unexpected Python exceptions are caught and encoded as failed results.
        """
        # Validate required fields
        if not request.resource_id:
            return ExecutionResult(
                success=False,
                dry_run=self.dry_run,
                action="unknown",
                rule_id=request.rule_id or "unknown",
                resource_id=request.resource_id or "",
                resource_type=request.resource_type or "",
                region=request.region or "",
                message="Execution aborted: resource_id is missing.",
                error="resource_id is required but was empty or null",
            )

        # Run pre-execution validations
        validation_service = ExecutionValidationService(self.session)
        validation_res = await validation_service.validate(request)
        if not validation_res.valid:
            logger.warning(
                "ExecutionService: validation failed for request %s (resource %s): %s",
                request.id,
                request.resource_id,
                validation_res.reason,
            )
            return ExecutionResult(
                success=False,
                dry_run=True,  # No modification is attempted
                action="validation_failed",
                rule_id=request.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=f"Validation failed: {validation_res.reason}",
                details={
                    "validation_reason": validation_res.reason,
                    "validation_details": validation_res.details,
                },
                error=validation_res.reason,
            )

        # Idempotency short-circuit: if target state was already reached, do not run executor
        if validation_res.details.get("already_completed") is True:
            logger.info(
                "ExecutionService: action already effectively completed for request %s", request.id
            )
            result = ExecutionResult(
                success=True,
                dry_run=self.dry_run,
                action="idempotent_no_op",
                rule_id=request.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    "Action is already effectively completed: "
                    f"{validation_res.reason or 'resource is in target state'}."
                ),
                details=validation_res.details,
            )
            from app.services.execution.verification import ExecutionVerificationService

            ver_result = await ExecutionVerificationService().verify(
                self.session,
                request,
                result,
            )
            result.details["verification"] = ver_result.to_dict()
            return result

        executor = self.get_executor(request.rule_id)

        if executor is None:
            logger.warning(
                "No executor registered for rule '%s' (request %s). "
                "Returning unsupported-rule result.",
                request.rule_id,
                request.id,
            )
            return ExecutionResult(
                success=False,
                dry_run=self.dry_run,
                action="unsupported",
                rule_id=request.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"No executor is registered for rule '{request.rule_id}'. "
                    f"Supported rules: {', '.join(get_supported_rule_ids())}."
                ),
                error=f"Unsupported rule_id: '{request.rule_id}'",
            )

        try:
            logger.info(
                "ExecutionService: dispatching rule '%s' for resource '%s' "
                "(dry_run=%s, request_id=%s)",
                request.rule_id,
                request.resource_id,
                self.dry_run,
                request.id,
            )
            # Enforce execution timeout limit of 15 seconds around executor dispatch
            result = await asyncio.wait_for(
                executor.execute(self.session, request, dry_run=self.dry_run),
                timeout=15.0,
            )
            logger.info(
                "ExecutionService: rule '%s' completed (success=%s, dry_run=%s)",
                request.rule_id,
                result.success,
                result.dry_run,
            )

            if result.success:
                from app.services.execution.verification import ExecutionVerificationService

                verification_svc = ExecutionVerificationService()
                ver_result = await verification_svc.verify(
                    self.session,
                    request,
                    result,
                )
                result.details["verification"] = ver_result.to_dict()
                if not ver_result.verified:
                    logger.warning(
                        "ExecutionService: verification failed for request %s (status=%s)",
                        request.id,
                        ver_result.status.value,
                    )
                    result.success = False
                    result.error = ver_result.error or ver_result.message
                    result.message = (
                        f"Mutation accepted but post-execution verification failed "
                        f"({ver_result.status.value}): {ver_result.message}"
                    )

            # If the executor returned a failed result, normalize any AWS error in details/error
            if not result.success and result.error and "verification" not in result.details:
                normalized = normalize_aws_error(RuntimeError(result.error))
                result.error = normalized["error_message"]
                result.message = (
                    f"AWS execution failed ({normalized['error_code']}): "
                    f"{normalized['error_message']}"
                )
                result.details["error_code"] = normalized["error_code"]

            return result

        except asyncio.TimeoutError:
            logger.error(
                "ExecutionService: execution timed out for request %s (rule %s)",
                request.id,
                request.rule_id,
            )
            return ExecutionResult(
                success=False,
                dry_run=self.dry_run,
                action=request.rule_id,
                rule_id=request.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    "Execution timed out: AWS operation exceeded the "
                    "timeout limit of 15 seconds."
                ),
                error="TimeoutError",
                details={"timeout_seconds": 15.0},
            )

        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "ExecutionService: unexpected error in executor for rule '%s': %s",
                request.rule_id,
                exc,
            )
            normalized = normalize_aws_error(exc)
            return ExecutionResult(
                success=False,
                dry_run=self.dry_run,
                action=request.rule_id,
                rule_id=request.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"AWS execution failed ({normalized['error_code']}): "
                    f"{normalized['error_message']}"
                ),
                error=normalized["error_message"],
                details={
                    "error_code": normalized["error_code"],
                    "raw_error": normalized["raw_error"],
                },
            )
