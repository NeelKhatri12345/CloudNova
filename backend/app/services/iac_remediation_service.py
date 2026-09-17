"""
IacRemediationRun service — foundation for Terraform/GitHub remediation workflow.

Phase 3B-1: create and read runs only. No GitHub writes or Terraform apply.
"""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    ApprovalStatus,
    AuditAction,
    IacRemediationRunStatus,
    TerraformManagementStatus,
)
from app.models.iac_remediation_run import IacRemediationRun
from app.repositories.approval_repository import ApprovalRequestRepository
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.iac_remediation_run_repository import IacRemediationRunRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.iac_remediation import (
    IacRemediationRunCreateRequest,
    IacRemediationRunListResponse,
    IacRemediationRunResponse,
)
from app.services.audit_service import AuditService
from app.services.iac_remediation_state_machine import (
    assert_iac_remediation_transition,
    is_active_iac_remediation_status,
)
from app.services.terraform.generators.ebs_gp2_to_gp3 import RULE_ID as EBS_GP2_TO_GP3_RULE
from app.services.terraform_management_service import TerraformManagementService

_SUPPORTED_RULES = frozenset({EBS_GP2_TO_GP3_RULE})
_EBS_VOLUME_TYPE = "ebs:volume"


class IacRemediationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.approval_repo = ApprovalRequestRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.run_repo = IacRemediationRunRepository(session)
        self.management_service = TerraformManagementService(session)
        self.audit_service = AuditService(session)

    async def create_run(
        self,
        user_id: int,
        body: IacRemediationRunCreateRequest,
    ) -> IacRemediationRunResponse:
        approval = await self._get_approval_for_user(user_id, body.approval_request_id)

        if approval.status != ApprovalStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "approval_not_eligible",
                    "message": "Approval must be in approved status to start IaC remediation.",
                    "status": approval.status.value,
                },
            )

        if approval.rule_id not in _SUPPORTED_RULES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "unsupported_rule",
                    "message": "This Terraform rule is not supported for IaC remediation yet.",
                },
            )

        if approval.resource_type != _EBS_VOLUME_TYPE:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "unsupported_resource_type",
                    "message": "Resource type is not supported for IaC remediation.",
                },
            )

        existing_for_approval = await self.run_repo.find_active_for_approval(approval.id)
        if (
            existing_for_approval is not None
            and is_active_iac_remediation_status(existing_for_approval.status)
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "active_remediation_exists",
                    "message": "An active IaC remediation run already exists for this approval.",
                },
            )

        active_resource = await self.run_repo.find_active_for_resource(
            approval.aws_account_id,
            approval.resource_id,
            approval.rule_id,
        )
        if active_resource is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "active_remediation_exists",
                    "message": "An active IaC remediation run already exists for this resource.",
                },
            )

        mgmt = await self.management_service.get_management_status(
            user_id,
            approval.aws_account_id,
            approval.resource_id,
            approval.resource_type,
        )
        if mgmt.management_status != TerraformManagementStatus.TERRAFORM_MANAGED:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_not_managed",
                    "message": mgmt.reason or "Resource is not Terraform-managed.",
                },
            )

        if mgmt.terraform_binding_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_binding_unavailable",
                    "message": "Terraform binding could not be resolved for this resource.",
                },
            )

        binding = await self.binding_repo.get_by_id(mgmt.terraform_binding_id)
        if binding is None or binding.aws_account_id != approval.aws_account_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Terraform binding not found.",
            )
        if not binding.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_binding_disabled",
                    "message": "Terraform binding is disabled.",
                },
            )

        run = await self.run_repo.create(
            {
                "approval_request_id": approval.id,
                "aws_account_id": approval.aws_account_id,
                "terraform_binding_id": binding.id,
                "initiated_by_user_id": user_id,
                "status": IacRemediationRunStatus.GENERATING,
                "rule_id": approval.rule_id,
                "resource_id": approval.resource_id,
                "resource_type": approval.resource_type,
                "terraform_address": mgmt.terraform_address,
                "terraform_resource_type": mgmt.terraform_resource_type,
                "repository_identifier": binding.repository_identifier,
                "default_branch": binding.default_branch,
            },
        )

        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_RUN_CREATED,
            target_type="iac_remediation_run",
            target_id=run.id,
            details={
                "approval_request_id": approval.id,
                "aws_account_id": approval.aws_account_id,
                "terraform_binding_id": binding.id,
                "rule_id": approval.rule_id,
                "resource_id": approval.resource_id,
                "status": run.status.value,
            },
        )

        return self._to_response(run)

    async def get_run(self, user_id: int, run_id: int) -> IacRemediationRunResponse:
        run = await self._get_run_for_user(user_id, run_id)
        return self._to_response(run)

    async def list_runs(
        self,
        user_id: int,
        account_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> IacRemediationRunListResponse:
        account = await self.accounts_repo.get_by_id_for_user(account_id, user_id)
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )
        rows = await self.run_repo.list_by_account_id(account.id, skip=skip, limit=limit)
        return IacRemediationRunListResponse(
            runs=[self._to_response(r) for r in rows],
            total=len(rows),
        )

    async def transition_run(
        self,
        user_id: int,
        run_id: int,
        target: IacRemediationRunStatus,
        *,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> IacRemediationRunResponse:
        """Service-controlled state transition (not exposed for arbitrary API mutation)."""
        await self._get_run_for_user(user_id, run_id)
        run = await self.run_repo.get_by_id_locked(run_id)
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")

        assert_iac_remediation_transition(run.status, target)
        update_data = {"status": target}
        if error_code is not None:
            update_data["error_code"] = error_code
        if error_message is not None:
            update_data["error_message"] = error_message

        updated = await self.run_repo.update(run.id, update_data)
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")

        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
            target_type="iac_remediation_run",
            target_id=updated.id,
            details={
                "previous_status": run.status.value,
                "status": target.value,
                "error_code": error_code,
            },
        )
        return self._to_response(updated)

    async def _get_approval_for_user(self, user_id: int, approval_request_id: int):
        approval = await self.approval_repo.get_by_id(approval_request_id)
        if approval is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Approval request not found.",
            )
        account = await self.accounts_repo.get_by_id_for_user(approval.aws_account_id, user_id)
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: AWS account does not belong to the user.",
            )
        return approval

    async def _get_run_for_user(self, user_id: int, run_id: int) -> IacRemediationRun:
        run = await self.run_repo.get_by_id(run_id)
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
        account = await self.accounts_repo.get_by_id_for_user(run.aws_account_id, user_id)
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: AWS account does not belong to the user.",
            )
        return run

    @staticmethod
    def _to_response(run: IacRemediationRun) -> IacRemediationRunResponse:
        return IacRemediationRunResponse.model_validate(run)
