"""
ApprovalRequest service.

State machine
─────────────
PENDING → APPROVED → EXECUTING → EXECUTED
                               → FAILED
PENDING → REJECTED

All other transitions are explicitly forbidden.
"""
import asyncio
from datetime import datetime
from typing import Any, Dict, FrozenSet, List, Mapping, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.models.approval_request import ApprovalRequest
from fastapi import HTTPException

from app.models.enums import ApprovalExecutionMode, ApprovalStatus, AuditAction
from app.repositories.approval_repository import ApprovalRequestRepository
from app.repositories.iac_remediation_run_repository import IacRemediationRunRepository
from app.schemas.approval import (
    ApprovalRemediationRunSummary,
    ApprovalRequestResponse,
)
from app.schemas.iac_remediation import IacRemediationRunCreateRequest
from app.services.approval_execution import validate_execution_mode_for_rule
from app.services.audit_service import AuditService
from app.services.iac_remediation_service import IacRemediationService

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Explicit transition table.
# Only the combinations listed here are valid.  Any other (from, to) pair will
# be rejected with a descriptive error before any database write is attempted.
# ---------------------------------------------------------------------------
_VALID_TRANSITIONS: Mapping[ApprovalStatus, FrozenSet[ApprovalStatus]] = {
    ApprovalStatus.PENDING:    frozenset({ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}),
    ApprovalStatus.APPROVED:   frozenset({ApprovalStatus.EXECUTING}),
    ApprovalStatus.EXECUTING:  frozenset({ApprovalStatus.EXECUTED, ApprovalStatus.FAILED}),
    ApprovalStatus.REJECTED:   frozenset(),
    ApprovalStatus.EXECUTED:   frozenset(),
    ApprovalStatus.FAILED:     frozenset(),
}


def _assert_transition(current: ApprovalStatus, target: ApprovalStatus) -> None:
    """Raise ValueError if ``current`` → ``target`` is not a permitted transition."""
    allowed = _VALID_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ValueError(
            f"Cannot transition from '{current.value}' to '{target.value}'. "
            f"Request is already in a terminal or incompatible state."
        )


# ---------------------------------------------------------------------------
# Background execution task — delegates to ExecutionService (dry_run=True)
# ---------------------------------------------------------------------------

async def execute_approval_request_background(request_id: int) -> None:
    """Run the execution framework for an approved request.

    Uses a fresh DB session (the HTTP request that spawned this task has already
    committed and closed its own session).

    Phase 3 Step 1: ExecutionService always operates in dry_run=True mode.
    No real AWS mutations are performed.
    """
    from app.services.execution import ExecutionService  # local import avoids circular

    async with AsyncSessionLocal() as session:
        repo = ApprovalRequestRepository(session)
        audit_service = AuditService(session)

        # Database-backed protection: acquire row lock to prevent concurrent races
        req = await repo.get_by_id_locked(request_id)
        if not req:
            logger.warning("execute_approval_request_background: request %s not found", request_id)
            return

        # Guard: only proceed if still in EXECUTING state.
        # Lock acquisition ensures no other spawned task will see EXECUTING after the first commits.
        if req.status != ApprovalStatus.EXECUTING:
            logger.info(
                "execute_approval_request_background: request %s already in status '%s', skipping.",
                request_id, req.status,
            )
            return

        execution_svc = ExecutionService(session, dry_run=False)
        exec_result = await execution_svc.execute(req)

        # Build complete, safe audit details (no AWS secrets/tokens/sensitive ARNs)
        audit_details = {
            "approval_request_id": req.id,
            "actor": f"user:{req.approver_id}" if req.approver_id else "system",
            "rule_id": req.rule_id,
            "resource_id": req.resource_id,
            "resource_type": req.resource_type,
            "action": exec_result.action,
            "previous_status": ApprovalStatus.EXECUTING.value,
            "dry_run": exec_result.dry_run,
            "live_mode": not exec_result.dry_run,
            "timestamp": datetime.utcnow().isoformat(),
            "execution_result_summary": exec_result.message,
        }

        if exec_result.success:
            _assert_transition(req.status, ApprovalStatus.EXECUTED)
            await repo.update(req.id, {
                "status": ApprovalStatus.EXECUTED,
                "execution_result": exec_result.to_dict(),
            })
            
            audit_details["resulting_status"] = ApprovalStatus.EXECUTED.value
            audit_details["success"] = True

            await audit_service.log(
                user_id=None,
                action=AuditAction.EXECUTE_SUCCESS,
                target_type="approval_request",
                target_id=req.id,
                details=audit_details,
            )
            logger.info("Approval request %s executed successfully (dry_run=%s).",
                        request_id, exec_result.dry_run)
        else:
            try:
                _assert_transition(req.status, ApprovalStatus.FAILED)
                await repo.update(req.id, {
                    "status": ApprovalStatus.FAILED,
                    "execution_result": exec_result.to_dict(),
                })
                
                audit_details["resulting_status"] = ApprovalStatus.FAILED.value
                audit_details["success"] = False
                audit_details["error"] = exec_result.error

                await audit_service.log(
                    user_id=None,
                    action=AuditAction.EXECUTE_FAILURE,
                    target_type="approval_request",
                    target_id=req.id,
                    details=audit_details,
                )
            except Exception as inner:  # noqa: BLE001
                logger.error(
                    "Failed to mark request %s as FAILED: %s", request_id, inner
                )


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class ApprovalService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = ApprovalRequestRepository(session)
        self.audit_service = AuditService(session)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _get_owned_account(self, aws_account_id: int, user_id: int):
        """Return the AWSAccount or raise ValueError if not owned by user."""
        from app.repositories.aws_account_repository import AWSAccountRepository
        repo = AWSAccountRepository(self.session)
        account = await repo.get_by_id(aws_account_id)
        if not account or account.user_id != user_id:
            raise ValueError("AWS account not found or access denied")
        return account

    async def _get_request_owned_by(
        self, request_id: int, user_id: int, *, locked: bool = False
    ) -> ApprovalRequest:
        """Fetch request and verify it belongs to the user.

        When *locked* is True, uses SELECT FOR UPDATE to prevent concurrent
        double-approval / double-rejection races.
        """
        if locked:
            req = await self.repository.get_by_id_locked(request_id)
        else:
            req = await self.repository.get_by_id(request_id)

        if not req:
            raise ValueError("Approval request not found")

        from app.repositories.aws_account_repository import AWSAccountRepository
        aws_account_repo = AWSAccountRepository(self.session)
        account = await aws_account_repo.get_by_id(req.aws_account_id)
        if not account or account.user_id != user_id:
            raise ValueError("Access denied to this approval request")

        return req

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------

    async def create_request(
        self,
        *,
        aws_account_id: int,
        requester_id: int,
        rule_id: str,
        resource_id: str,
        resource_type: str,
        region: str,
        estimated_savings: Optional[float] = None,
        currency: str = "USD",
        evidence: Dict[str, Any],
        execution_mode: ApprovalExecutionMode = ApprovalExecutionMode.DIRECT_AWS,
    ) -> ApprovalRequest:
        """Create a new human approval request for an optimization finding."""
        await self._get_owned_account(aws_account_id, requester_id)
        validate_execution_mode_for_rule(execution_mode, rule_id)

        # Retest configuration rules:
        from app.core.config import get_settings
        settings = get_settings()

        if not settings.ALLOW_APPROVAL_RETEST:
            # RETEST IS DISABLED: Check if any request exists in any status
            existing = await self.repository.get_any_by_resource_and_rule(
                aws_account_id=aws_account_id,
                resource_id=resource_id,
                rule_id=rule_id,
            )
            if existing:
                raise ValueError(
                    f"An approval request already exists for resource '{resource_id}' "
                    f"and rule '{rule_id}' (status: {existing.status.value}). Retest is disabled."
                )
        else:
            # RETEST IS ENABLED: Only block if there is an active (pending, approved, executing) request
            active = await self.repository.get_active_by_resource_and_rule(
                aws_account_id=aws_account_id,
                resource_id=resource_id,
                rule_id=rule_id,
            )
            if active:
                raise ValueError(
                    f"An active approval request already exists for resource '{resource_id}' "
                    f"and rule '{rule_id}' (status: {active.status.value})"
                )

        req = await self.repository.create({
            "aws_account_id": aws_account_id,
            "requester_id": requester_id,
            "rule_id": rule_id,
            "resource_id": resource_id,
            "resource_type": resource_type,
            "region": region,
            "estimated_savings": estimated_savings,
            "currency": currency,
            "evidence": evidence,
            "status": ApprovalStatus.PENDING,
            "execution_mode": execution_mode,
        })

        await self.audit_service.log(
            user_id=requester_id,
            action=AuditAction.REQUEST_APPROVAL,
            target_type="approval_request",
            target_id=req.id,
            details={
                "message": f"Requested execution approval for '{resource_id}'",
                "rule_id": rule_id,
                "resource_id": resource_id,
                "execution_mode": execution_mode.value,
            },
        )
        return req

    async def to_response(self, req: ApprovalRequest) -> ApprovalRequestResponse:
        run_repo = IacRemediationRunRepository(self.session)
        run = await run_repo.get_latest_for_approval(req.id)
        summary = (
            ApprovalRemediationRunSummary(id=run.id, status=run.status) if run is not None else None
        )
        payload = {
            name: getattr(req, name)
            for name in ApprovalRequestResponse.model_fields
            if name not in ("iac_remediation_run", "requester", "approver")
        }
        requester = getattr(req, "requester", None)
        approver = getattr(req, "approver", None)
        if isinstance(getattr(requester, "username", None), str):
            payload["requester"] = requester
        if isinstance(getattr(approver, "username", None), str):
            payload["approver"] = approver
        base = ApprovalRequestResponse.model_validate(payload)
        return base.model_copy(update={"iac_remediation_run": summary})

    async def get_request(self, request_id: int, user_id: int) -> Optional[ApprovalRequest]:
        """Return the request if owned by user; raise ValueError if access denied."""
        return await self._get_request_owned_by(request_id, user_id, locked=False)

    async def list_requests(
        self,
        aws_account_id: int,
        user_id: int,
        *,
        status: Optional[ApprovalStatus] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[ApprovalRequest]:
        await self._get_owned_account(aws_account_id, user_id)
        return await self.repository.list_by_account_id(
            aws_account_id,
            status=status,
            skip=skip,
            limit=limit,
        )

    async def approve_request(self, request_id: int, approver_id: int) -> ApprovalRequest:
        """Approve and trigger simulated execution.

        Uses SELECT FOR UPDATE to prevent two concurrent approve requests from
        both succeeding (race-condition protection).
        """
        req = await self._get_request_owned_by(request_id, approver_id, locked=True)

        # Validate state-machine transition
        _assert_transition(req.status, ApprovalStatus.APPROVED)

        now = datetime.utcnow()
        req = await self.repository.update(req.id, {
            "status": ApprovalStatus.APPROVED,
            "approver_id": approver_id,
            "approved_at": now,
        })
        await self.audit_service.log(
            user_id=approver_id,
            action=AuditAction.APPROVE,
            target_type="approval_request",
            target_id=req.id,
            details={
                "message": f"Request approved by user {approver_id}",
                "execution_mode": req.execution_mode.value,
            },
        )

        if req.execution_mode == ApprovalExecutionMode.TERRAFORM_IAC:
            await self._start_terraform_remediation(req, approver_id)
            return req

        # Transition to EXECUTING (validated by state machine)
        _assert_transition(req.status, ApprovalStatus.EXECUTING)
        req = await self.repository.update(req.id, {
            "status": ApprovalStatus.EXECUTING,
        })
        await self.audit_service.log(
            user_id=approver_id,
            action=AuditAction.EXECUTE_START,
            target_type="approval_request",
            target_id=req.id,
            details={"message": "Direct AWS execution task spawned"},
        )

        asyncio.create_task(execute_approval_request_background(req.id))

        return req

    async def _start_terraform_remediation(
        self,
        req: ApprovalRequest,
        approver_id: int,
    ) -> None:
        """Create IaC remediation run for an approved Terraform-mode request."""
        run_repo = IacRemediationRunRepository(self.session)
        existing = await run_repo.get_latest_for_approval(req.id)
        if existing is not None:
            return

        iac_service = IacRemediationService(self.session)
        try:
            await iac_service.create_run(
                approver_id,
                IacRemediationRunCreateRequest(approval_request_id=req.id),
            )
        except HTTPException as exc:
            detail = exc.detail
            if isinstance(detail, dict):
                message = detail.get("message", str(detail))
            else:
                message = str(detail)
            raise ValueError(message) from exc

    async def reject_request(
        self,
        request_id: int,
        approver_id: int,
        reason: str,
    ) -> ApprovalRequest:
        """Reject approval request.

        Uses SELECT FOR UPDATE to prevent approve+reject race conditions.
        """
        req = await self._get_request_owned_by(request_id, approver_id, locked=True)

        # Validate state-machine transition
        _assert_transition(req.status, ApprovalStatus.REJECTED)

        now = datetime.utcnow()
        req = await self.repository.update(req.id, {
            "status": ApprovalStatus.REJECTED,
            "approver_id": approver_id,
            "rejected_at": now,
            "rejection_reason": reason,
        })
        await self.audit_service.log(
            user_id=approver_id,
            action=AuditAction.REJECT,
            target_type="approval_request",
            target_id=req.id,
            details={
                "message": f"Request rejected by user {approver_id}",
                "reason": reason,
                "resource_id": req.resource_id,
            },
        )
        return req
