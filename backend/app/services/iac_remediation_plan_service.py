"""
IaC remediation Terraform plan execution (Phase 3C).

PR_CREATED -> PLAN_RUNNING -> PLAN_PASSED | PLAN_FAILED

Plans the exact GitHub remediation branch/commit — not the default branch.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.config import get_settings
from app.integrations.github.auth import GitHubAppCredentials
from app.integrations.github.client import GitHubClient
from app.integrations.github.errors import GitHubError
from app.models.enums import AuditAction, IacRemediationRunStatus
from app.models.iac_remediation_run import IacRemediationRun
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.iac_remediation_run_repository import IacRemediationRunRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.iac_remediation import IacRemediationRunResponse
from app.services.audit_service import AuditService
from app.services.iac_remediation_state_machine import assert_iac_remediation_transition
from app.services.terraform.plan_execution import (
    PlanExecutionResult,
    run_ebs_gp2_to_gp3_plan_pipeline,
    safe_plan_summary_dict,
)
from app.services.terraform.plan_workspace import build_workspace_file_map
from app.services.terraform.source_provider import TerraformSourceError
from app.services.terraform.source_resolver import binding_uses_github_source, resolve_terraform_source_provider
from app.services.terraform.terraform_cli import TerraformCliRunner

_SUPPORTED_RULE = "ebs_gp2_to_gp3"


class IacRemediationPlanService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        github_client: Optional[GitHubClient] = None,
        cli_runner: Optional[TerraformCliRunner] = None,
        source_provider=None,
    ) -> None:
        self.session = session
        self._github_client_override = github_client
        self._source_provider_override = source_provider

        self.accounts_repo = AWSAccountRepository(session)
        self.run_repo = IacRemediationRunRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.audit_service = AuditService(session)

        settings = get_settings()
        self._cli = cli_runner or TerraformCliRunner(
            settings.TERRAFORM_BINARY_PATH,
            init_timeout_seconds=settings.TERRAFORM_INIT_TIMEOUT_SECONDS,
            plan_timeout_seconds=settings.TERRAFORM_PLAN_TIMEOUT_SECONDS,
            show_timeout_seconds=settings.TERRAFORM_SHOW_TIMEOUT_SECONDS,
        )

    async def run_plan(self, user_id: int, run_id: int) -> IacRemediationRunResponse:
        run = await self._get_run_for_user(user_id, run_id)

        if run.status == IacRemediationRunStatus.PLAN_PASSED:
            return IacRemediationRunResponse.model_validate(run)

        if run.status == IacRemediationRunStatus.PLAN_RUNNING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "plan_already_running",
                    "message": "A plan is already running for this remediation run.",
                },
            )

        if run.status != IacRemediationRunStatus.PR_CREATED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "only PR_CREATED runs can start planning."
                    ),
                },
            )

        if run.rule_id != _SUPPORTED_RULE:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "unsupported_rule",
                    "message": "This rule is not supported for remediation planning.",
                },
            )

        if not run.remediation_branch or not run.commit_sha:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": "Remediation branch and commit SHA are required before planning.",
                },
            )

        if not run.terraform_address:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_not_managed",
                    "message": "Terraform address is not available for this run.",
                },
            )

        binding = await self.binding_repo.get_by_id(run.terraform_binding_id)
        if binding is None or not binding.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_binding_unavailable",
                    "message": "Terraform binding is not available.",
                },
            )

        if (
            run.repository_identifier
            and binding.repository_identifier
            and run.repository_identifier.strip() != binding.repository_identifier.strip()
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "github_repository_mismatch",
                    "message": "Remediation repository does not match the Terraform binding.",
                },
            )

        account = await self.accounts_repo.get_by_id_for_user(run.aws_account_id, user_id)
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )

        planned_ref = run.commit_sha
        try:
            planned_ref = await self._verify_github_integrity(run, binding)
        except HTTPException:
            raise
        except GitHubError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"error_code": exc.code or "github_api_unavailable", "message": str(exc)},
            )

        started_at = datetime.now(timezone.utc)
        locked = await self.run_repo.get_by_id_locked(run_id)
        if locked is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
        if locked.status != IacRemediationRunStatus.PR_CREATED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": "Remediation state changed before plan could start.",
                },
            )

        assert_iac_remediation_transition(locked.status, IacRemediationRunStatus.PLAN_RUNNING)
        await self.run_repo.update(
            run_id,
            {
                "status": IacRemediationRunStatus.PLAN_RUNNING,
                "plan_started_at": started_at,
                "planned_commit_sha": planned_ref,
                "error_code": None,
                "error_message": None,
            },
        )

        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_PLAN_STARTED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "planned_commit_sha": planned_ref[:12],
                "remediation_branch": run.remediation_branch,
                "repository": run.repository_identifier,
            },
        )

        try:
            provider = self._source_provider_override or resolve_terraform_source_provider(binding)
            source_files = await provider.load_terraform_root_files(binding, git_ref=planned_ref)
        except TerraformSourceError as exc:
            return await self._finish_failed(
                user_id,
                run_id,
                error_code=exc.code or "terraform_source_unavailable",
                error_message=str(exc),
                planned_ref=planned_ref,
                started_at=started_at,
            )

        workspace_files = [
            f
            for f in source_files
            if f.relative_path.endswith(".tf") or f.relative_path == ".terraform.lock.hcl"
        ]
        file_map = build_workspace_file_map(workspace_files)
        if not file_map:
            return await self._finish_failed(
                user_id,
                run_id,
                error_code="terraform_source_unavailable",
                error_message="No Terraform source files loaded for remediation commit.",
                planned_ref=planned_ref,
                started_at=started_at,
            )

        monotonic_start = time.monotonic()

        def _execute() -> PlanExecutionResult:
            return run_ebs_gp2_to_gp3_plan_pipeline(
                self._cli,
                file_map,
                account,
                expected_address=run.terraform_address,
                rule_id=run.rule_id,
                started_monotonic=monotonic_start,
            )

        exec_result = await run_blocking(_execute)
        summary = safe_plan_summary_dict(exec_result, expected_address=run.terraform_address)
        summary_json = json.dumps(summary)

        if exec_result.safe and exec_result.status in {"safe", "no_op"}:
            return await self._finish_passed(
                user_id,
                run_id,
                planned_ref=planned_ref,
                plan_summary=summary_json,
                started_at=started_at,
                exec_result=exec_result,
            )

        reason = exec_result.reason_code or "terraform_plan_failed"
        if exec_result.status == "unsafe":
            reason = "terraform_safety_validation_failed"
        if exec_result.status == "timeout":
            reason = "terraform_plan_timeout"
        if reason == "invalid_plan_json":
            reason = "terraform_invalid_plan"

        return await self._finish_failed(
            user_id,
            run_id,
            error_code=reason[:64],
            error_message=(exec_result.message or "Terraform plan validation failed.")[:1024],
            planned_ref=planned_ref,
            plan_summary=summary_json,
            started_at=started_at,
            exec_result=exec_result,
        )

    async def _verify_github_integrity(
        self,
        run: IacRemediationRun,
        binding,
    ) -> str:
        """Return the commit SHA to plan (immutable ref). Fail closed on drift."""
        if not binding_uses_github_source(binding):
            return run.commit_sha

        client = self._build_github_client()
        installation_id = int(binding.github_installation_id)
        repo_id = binding.repository_identifier
        branch = run.remediation_branch
        expected_commit = run.commit_sha

        try:
            try:
                branch_tip = await client.get_branch_sha(repo_id, branch, installation_id)
            except GitHubError as exc:
                if exc.code == "github_branch_not_found":
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={
                            "error_code": "github_branch_not_found",
                            "message": "Remediation branch was not found on GitHub.",
                        },
                    ) from exc
                raise

            try:
                resolved_commit = await client.get_commit_sha(repo_id, expected_commit, installation_id)
            except GitHubError as exc:
                if exc.code == "github_commit_not_found":
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={
                            "error_code": "github_commit_not_found",
                            "message": "Remediation commit was not found on GitHub.",
                        },
                    ) from exc
                raise

            if branch_tip != resolved_commit:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error_code": "github_branch_changed",
                        "message": (
                            "Remediation branch tip does not match the recorded commit SHA. "
                            "Reconcile the run before planning."
                        ),
                    },
                )

            return resolved_commit
        finally:
            if self._github_client_override is None:
                await client.close()

    async def _finish_passed(
        self,
        user_id: int,
        run_id: int,
        *,
        planned_ref: str,
        plan_summary: str,
        started_at: datetime,
        exec_result: PlanExecutionResult,
    ) -> IacRemediationRunResponse:
        completed = datetime.now(timezone.utc)
        locked = await self.run_repo.get_by_id_locked(run_id)
        if locked is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
        assert_iac_remediation_transition(locked.status, IacRemediationRunStatus.PLAN_PASSED)
        updated = await self.run_repo.update(
            run_id,
            {
                "status": IacRemediationRunStatus.PLAN_PASSED,
                "planned_commit_sha": planned_ref,
                "plan_summary": plan_summary,
                "plan_completed_at": completed,
                "error_code": None,
                "error_message": None,
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_PLAN_PASSED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "planned_commit_sha": planned_ref[:12],
                "plan_status": exec_result.status,
                "safe": exec_result.safe,
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "previous_status": IacRemediationRunStatus.PLAN_RUNNING.value,
                "status": IacRemediationRunStatus.PLAN_PASSED.value,
            },
        )
        return IacRemediationRunResponse.model_validate(updated)

    async def _finish_failed(
        self,
        user_id: int,
        run_id: int,
        *,
        error_code: str,
        error_message: str,
        planned_ref: str,
        started_at: datetime,
        plan_summary: Optional[str] = None,
        exec_result: Optional[PlanExecutionResult] = None,
    ) -> IacRemediationRunResponse:
        completed = datetime.now(timezone.utc)
        locked = await self.run_repo.get_by_id_locked(run_id)
        if locked is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
        if locked.status == IacRemediationRunStatus.PLAN_RUNNING:
            assert_iac_remediation_transition(locked.status, IacRemediationRunStatus.PLAN_FAILED)
        updated = await self.run_repo.update(
            run_id,
            {
                "status": IacRemediationRunStatus.PLAN_FAILED,
                "planned_commit_sha": planned_ref,
                "plan_summary": plan_summary,
                "plan_completed_at": completed,
                "error_code": error_code[:64],
                "error_message": error_message[:1024],
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_PLAN_FAILED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "error_code": error_code,
                "planned_commit_sha": planned_ref[:12],
                "plan_status": exec_result.status if exec_result else None,
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "previous_status": IacRemediationRunStatus.PLAN_RUNNING.value,
                "status": IacRemediationRunStatus.PLAN_FAILED.value,
            },
        )
        return IacRemediationRunResponse.model_validate(updated)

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

    def _build_github_client(self) -> GitHubClient:
        if self._github_client_override is not None:
            return self._github_client_override
        settings = get_settings()
        creds: Optional[GitHubAppCredentials] = None
        if settings.GITHUB_APP_ID and settings.GITHUB_APP_PRIVATE_KEY:
            key = settings.GITHUB_APP_PRIVATE_KEY.get_secret_value()
            key = key.replace("\\n", "\n")
            creds = GitHubAppCredentials(
                app_id=str(settings.GITHUB_APP_ID),
                private_key_pem=key,
            )
        return GitHubClient(
            api_base_url=settings.GITHUB_API_BASE_URL,
            credentials=creds,
            timeout_seconds=float(settings.GITHUB_HTTP_TIMEOUT_SECONDS),
        )
