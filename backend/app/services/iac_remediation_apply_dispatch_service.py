"""
Dispatch GitHub Actions apply workflow after merge (Phase 3D-2B).

Uses workflow_dispatch with ref = TerraformBinding.default_branch after verifying
the branch HEAD equals merged_commit_sha. Does not dispatch on raw commit SHA ref.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.integrations.github.auth import GitHubAppCredentials
from app.integrations.github.client import GitHubClient
from app.integrations.github.errors import GitHubError
from app.models.enums import AuditAction, IacRemediationRunStatus
from app.models.iac_remediation_run import IacRemediationRun
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.iac_remediation_run_repository import IacRemediationRunRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.services.audit_service import AuditService
from app.services.iac_remediation_apply_service import CLOUDNOVA_APPLY_WORKFLOW

SUPPORTED_APPLY_RULE_ID = "ebs_gp2_to_gp3"


class IacRemediationApplyDispatchService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        github_client: Optional[GitHubClient] = None,
    ) -> None:
        self.session = session
        self._github_client_override = github_client
        self.run_repo = IacRemediationRunRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.accounts_repo = AWSAccountRepository(session)
        self.audit_service = AuditService(session)

    async def dispatch_if_needed(self, run_id: int, *, user_id: Optional[int]) -> None:
        """
        Idempotent workflow dispatch for an APPLYING run.

        Skips if apply_workflow_dispatched_at is already set.
        """
        run = await self.run_repo.get_by_id(run_id)
        if run is None:
            return
        if run.status != IacRemediationRunStatus.APPLYING:
            return
        if run.apply_workflow_dispatched_at is not None:
            return

        self._require_supported_rule(run)
        if not run.merged_commit_sha:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "missing_merged_commit_sha",
                    "message": "merged_commit_sha is required before apply dispatch.",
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
        if binding.id != run.terraform_binding_id or binding.aws_account_id != run.aws_account_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "binding_account_mismatch",
                    "message": "Terraform binding does not match remediation AWS account.",
                },
            )
        if not binding.apply_role_arn:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "missing_apply_role_arn",
                    "message": "Terraform binding apply_role_arn is not configured.",
                },
            )
        if not binding.github_installation_id or not binding.repository_identifier:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "github_not_configured",
                    "message": "GitHub installation and repository are required.",
                },
            )

        default_branch = (binding.default_branch or run.default_branch or "main").strip()
        if not default_branch:
            default_branch = "main"

        settings = get_settings()
        api_url = (settings.CLOUDNOVA_PUBLIC_API_URL or "").rstrip("/")
        if not api_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "error_code": "cloudnova_api_url_not_configured",
                    "message": "CLOUDNOVA_PUBLIC_API_URL is not configured.",
                },
            )

        account = await self.accounts_repo.get_by_id(run.aws_account_id)
        aws_region = account.default_region if account else "us-east-1"

        client = self._build_github_client()
        try:
            branch_head = await client.get_branch_sha(
                binding.repository_identifier,
                default_branch,
                int(binding.github_installation_id),
            )
        except GitHubError as exc:
            await self._audit_dispatch_failed(run_id, user_id, exc.code or "github_api_error")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"error_code": exc.code, "message": str(exc)},
            ) from exc
        finally:
            if self._github_client_override is None:
                await client.close()

        if branch_head != run.merged_commit_sha:
            await self._audit_dispatch_failed(
                run_id,
                user_id,
                "default_branch_head_mismatch",
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "default_branch_head_mismatch",
                    "message": (
                        f"Default branch '{default_branch}' HEAD does not match merged_commit_sha. "
                        "Apply dispatch aborted (fail closed)."
                    ),
                },
            )

        inputs = {
            "remediation_run_id": str(run.id),
            "merged_commit_sha": run.merged_commit_sha,
            "terraform_root_path": binding.terraform_root_path or "",
            "cloudnova_api_url": api_url,
            "aws_region": aws_region,
            "rule_id": run.rule_id,
            "terraform_address": run.terraform_address or "",
        }

        client = self._build_github_client()
        try:
            await client.dispatch_workflow(
                binding.repository_identifier,
                CLOUDNOVA_APPLY_WORKFLOW,
                ref=default_branch,
                inputs=inputs,
                installation_id=int(binding.github_installation_id),
            )
        except GitHubError as exc:
            await self._audit_dispatch_failed(run_id, user_id, exc.code or "dispatch_failed")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"error_code": exc.code, "message": str(exc)},
            ) from exc
        finally:
            if self._github_client_override is None:
                await client.close()

        now = datetime.now(timezone.utc)
        await self.run_repo.update(
            run_id,
            {"apply_workflow_dispatched_at": now},
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_APPLY_DISPATCHED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "repository": binding.repository_identifier,
                "dispatch_ref": default_branch,
                "merged_commit_sha": run.merged_commit_sha[:12],
                "workflow": CLOUDNOVA_APPLY_WORKFLOW,
            },
        )

    @staticmethod
    def _require_supported_rule(run: IacRemediationRun) -> None:
        if run.rule_id != SUPPORTED_APPLY_RULE_ID:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "unsupported_apply_rule",
                    "message": (
                        f"Real Terraform apply is only supported for rule '{SUPPORTED_APPLY_RULE_ID}'."
                    ),
                },
            )

    async def _audit_dispatch_failed(
        self, run_id: int, user_id: Optional[int], error_code: str
    ) -> None:
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_APPLY_DISPATCH_FAILED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={"error_code": error_code[:64]},
        )

    def _build_github_client(self) -> GitHubClient:
        if self._github_client_override is not None:
            return self._github_client_override
        settings = get_settings()
        creds: Optional[GitHubAppCredentials] = None
        if settings.GITHUB_APP_ID and settings.GITHUB_APP_PRIVATE_KEY:
            key = settings.GITHUB_APP_PRIVATE_KEY.get_secret_value().replace("\\n", "\n")
            creds = GitHubAppCredentials(
                app_id=str(settings.GITHUB_APP_ID),
                private_key_pem=key,
            )
        return GitHubClient(
            api_base_url=settings.GITHUB_API_BASE_URL,
            credentials=creds,
            timeout_seconds=float(settings.GITHUB_HTTP_TIMEOUT_SECONDS),
        )
