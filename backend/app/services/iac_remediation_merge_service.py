"""
IaC remediation merge detection (Phase 3D-1).

Workflow:
  PLAN_PASSED  -> AWAITING_MERGE   (start_awaiting_merge)
  AWAITING_MERGE -> APPLYING       (check_merge, when PR is confirmed merged
                                    and commit integrity passes)

Does NOT merge PRs.
Does NOT execute terraform apply (deferred to Phase 3D-2).
Does NOT mutate AWS.
"""
from __future__ import annotations

from dataclasses import dataclass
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
from app.schemas.iac_remediation import IacRemediationRunResponse
from app.services.audit_service import AuditService
from app.services.iac_remediation_apply_dispatch_service import (
    IacRemediationApplyDispatchService,
    SUPPORTED_APPLY_RULE_ID,
)
from app.services.iac_remediation_state_machine import assert_iac_remediation_transition


@dataclass(frozen=True)
class MergeCheckResult:
    """Safe merge-check outcome — no GitHub tokens, no Terraform state."""

    merged: bool
    status_code: str  # "not_merged" | "merged" | "closed_without_merge" | "pr_not_found"
    merge_commit_sha: Optional[str] = None
    head_sha_at_check: Optional[str] = None
    message: Optional[str] = None


# ------------------------------------------------------------------
# Apply contract (Phase 3D-2 will consume these fields)
# ------------------------------------------------------------------

@dataclass(frozen=True)
class ApplyContract:
    """
    Safe metadata handed off to Phase 3D-2 terraform apply execution.

    No credentials, tokens, Terraform state, or full plan JSON.
    """

    remediation_run_id: int
    repository_identifier: str
    remediation_branch: str
    pull_request_number: int
    planned_commit_sha: str
    merged_commit_sha: str
    aws_account_id: int
    terraform_binding_id: int
    rule_id: str
    terraform_address: str


class IacRemediationMergeService:
    """Drive PR_CREATED runs to AWAITING_MERGE and detect merge → APPLYING."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        github_client: Optional[GitHubClient] = None,
    ) -> None:
        self.session = session
        self._github_client_override = github_client

        self.accounts_repo = AWSAccountRepository(session)
        self.run_repo = IacRemediationRunRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.audit_service = AuditService(session)

    # ------------------------------------------------------------------
    # Public: set run awaiting merge
    # ------------------------------------------------------------------

    async def start_awaiting_merge(
        self, user_id: int, run_id: int
    ) -> IacRemediationRunResponse:
        """
        Transition PLAN_PASSED -> AWAITING_MERGE.

        Idempotent: if already AWAITING_MERGE or beyond, return the current run.
        """
        run = await self._get_run_for_user(user_id, run_id)

        if run.status == IacRemediationRunStatus.AWAITING_MERGE:
            return IacRemediationRunResponse.model_validate(run)

        if run.status in (
            IacRemediationRunStatus.APPLYING,
            IacRemediationRunStatus.APPLIED,
        ):
            return IacRemediationRunResponse.model_validate(run)

        if run.status != IacRemediationRunStatus.PLAN_PASSED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "only PLAN_PASSED runs can transition to AWAITING_MERGE."
                    ),
                },
            )

        self._require_pr_metadata(run)

        now = datetime.now(timezone.utc)
        locked = await self.run_repo.get_by_id_locked(run_id)
        if locked is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
        assert_iac_remediation_transition(locked.status, IacRemediationRunStatus.AWAITING_MERGE)

        updated = await self.run_repo.update(
            run_id,
            {
                "status": IacRemediationRunStatus.AWAITING_MERGE,
                "awaiting_merge_at": now,
                "error_code": None,
                "error_message": None,
            },
        )

        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_AWAITING_MERGE,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "pr_number": run.pull_request_number,
                "repository": run.repository_identifier,
                "planned_commit_sha": (run.planned_commit_sha or "")[:12],
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "previous_status": IacRemediationRunStatus.PLAN_PASSED.value,
                "status": IacRemediationRunStatus.AWAITING_MERGE.value,
            },
        )
        return IacRemediationRunResponse.model_validate(updated)

    # ------------------------------------------------------------------
    # Public: check GitHub PR merge state
    # ------------------------------------------------------------------

    async def check_merge(
        self, user_id: int, run_id: int
    ) -> IacRemediationRunResponse:
        """
        Query GitHub for the PR merge state.

        If merged and commit integrity passes → AWAITING_MERGE -> APPLYING.
        If not merged yet → return run as-is (caller may poll again).
        If closed without merge → raise HTTP 409 with pr_closed_without_merge.
        Never merges the PR; never applies Terraform.
        """
        run = await self._get_run_for_user(user_id, run_id)

        # Already terminal / complete — return immediately.
        if run.status == IacRemediationRunStatus.APPLIED:
            return IacRemediationRunResponse.model_validate(run)
        if run.status == IacRemediationRunStatus.APPLYING:
            return IacRemediationRunResponse.model_validate(run)

        if run.status not in (
            IacRemediationRunStatus.PLAN_PASSED,
            IacRemediationRunStatus.AWAITING_MERGE,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "merge checks are only allowed for PLAN_PASSED or AWAITING_MERGE runs."
                    ),
                },
            )

        self._require_pr_metadata(run)

        binding = await self.binding_repo.get_by_id(run.terraform_binding_id)
        if binding is None or not binding.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_binding_unavailable",
                    "message": "Terraform binding is not available.",
                },
            )

        self._verify_repository_matches(run, binding)

        installation_id = binding.github_installation_id
        if not installation_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "github_authentication_failed",
                    "message": "GitHub App installation is not configured for this binding.",
                },
            )

        client = self._build_github_client()
        try:
            pr_data = await client.get_pull_request(
                binding.repository_identifier,
                run.pull_request_number,
                int(installation_id),
            )
        except GitHubError as exc:
            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.IAC_REMEDIATION_MERGE_CHECK_FAILED,
                target_type="iac_remediation_run",
                target_id=run_id,
                details={"error_code": exc.code, "pr_number": run.pull_request_number},
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"error_code": exc.code or "github_api_unavailable", "message": str(exc)},
            ) from exc

        branch_head: str = ""
        default_branch = (binding.default_branch or run.default_branch or "main").strip()
        try:
            state = pr_data.get("state", "")
            is_merged = bool(pr_data.get("merged"))
            merge_commit_sha = pr_data.get("merge_commit_sha") or None
            head_sha = pr_data.get("head_sha") or ""

            if state == "closed" and not is_merged:
                await self.audit_service.log(
                    user_id=user_id,
                    action=AuditAction.IAC_REMEDIATION_MERGE_CHECK_FAILED,
                    target_type="iac_remediation_run",
                    target_id=run_id,
                    details={
                        "error_code": "pr_closed_without_merge",
                        "pr_number": run.pull_request_number,
                        "pr_state": state,
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error_code": "pr_closed_without_merge",
                        "message": "The remediation PR was closed without being merged.",
                    },
                )

            if not is_merged:
                return IacRemediationRunResponse.model_validate(run)

            planned = run.planned_commit_sha or ""
            if planned and head_sha and head_sha != planned:
                await self.audit_service.log(
                    user_id=user_id,
                    action=AuditAction.IAC_REMEDIATION_MERGE_CHECK_FAILED,
                    target_type="iac_remediation_run",
                    target_id=run_id,
                    details={
                        "error_code": "pr_head_changed_after_plan",
                        "planned_commit_sha": planned[:12],
                        "current_head_sha": head_sha[:12],
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error_code": "pr_head_changed_after_plan",
                        "message": (
                            "The PR head commit changed after plan validation. "
                            "Re-run the plan before proceeding."
                        ),
                    },
                )

            if not merge_commit_sha:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail={
                        "error_code": "github_invalid_response",
                        "message": "GitHub did not return a merge commit SHA.",
                    },
                )

            if run.rule_id != SUPPORTED_APPLY_RULE_ID:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail={
                        "error_code": "unsupported_apply_rule",
                        "message": (
                            f"Real apply is only supported for rule '{SUPPORTED_APPLY_RULE_ID}'."
                        ),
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

            branch_head = await client.get_branch_sha(
                binding.repository_identifier,
                default_branch,
                int(installation_id),
            )
        except GitHubError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"error_code": exc.code, "message": str(exc)},
            ) from exc
        finally:
            if self._github_client_override is None:
                await client.close()

        if branch_head != merge_commit_sha:
            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.IAC_REMEDIATION_MERGE_CHECK_FAILED,
                target_type="iac_remediation_run",
                target_id=run_id,
                details={
                    "error_code": "default_branch_head_mismatch",
                    "default_branch": default_branch,
                    "branch_head_sha": branch_head[:12],
                    "merged_commit_sha": merge_commit_sha[:12],
                },
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "default_branch_head_mismatch",
                    "message": (
                        f"Default branch '{default_branch}' HEAD does not match the merged "
                        "commit SHA. Apply workflow will not be dispatched."
                    ),
                },
            )

        # ── Transition AWAITING_MERGE -> APPLYING ──────────────────────
        now = datetime.now(timezone.utc)

        # Auto-advance PLAN_PASSED → AWAITING_MERGE if the human merged before
        # CloudNova called await-merge explicitly (uncommon but valid).
        locked = await self.run_repo.get_by_id_locked(run_id)
        if locked is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")

        current = locked.status
        if current == IacRemediationRunStatus.PLAN_PASSED:
            # Advance through AWAITING_MERGE first, then APPLYING.
            assert_iac_remediation_transition(current, IacRemediationRunStatus.AWAITING_MERGE)
            await self.run_repo.update(
                run_id,
                {
                    "status": IacRemediationRunStatus.AWAITING_MERGE,
                    "awaiting_merge_at": now,
                },
            )
            locked = await self.run_repo.get_by_id_locked(run_id)
            if locked is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
            current = locked.status

        if current == IacRemediationRunStatus.APPLYING:
            dispatch = IacRemediationApplyDispatchService(
                self.session,
                github_client=self._github_client_override,
            )
            await dispatch.dispatch_if_needed(run_id, user_id=user_id)
            refreshed = await self.run_repo.get_by_id(run_id)
            return IacRemediationRunResponse.model_validate(refreshed or locked)

        assert_iac_remediation_transition(current, IacRemediationRunStatus.APPLYING)
        updated = await self.run_repo.update(
            run_id,
            {
                "status": IacRemediationRunStatus.APPLYING,
                "merged_commit_sha": merge_commit_sha,
                "applying_at": now,
                "error_code": None,
                "error_message": None,
            },
        )

        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_MERGE_DETECTED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "pr_number": run.pull_request_number,
                "merge_commit_sha": merge_commit_sha[:12],
                "planned_commit_sha": planned[:12],
                "repository": binding.repository_identifier,
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_APPLYING_ENTERED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "merge_commit_sha": merge_commit_sha[:12],
            },
        )
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "previous_status": IacRemediationRunStatus.AWAITING_MERGE.value,
                "status": IacRemediationRunStatus.APPLYING.value,
            },
        )

        dispatch = IacRemediationApplyDispatchService(
            self.session,
            github_client=self._github_client_override,
        )
        await dispatch.dispatch_if_needed(run_id, user_id=user_id)
        refreshed = await self.run_repo.get_by_id(run_id)
        return IacRemediationRunResponse.model_validate(refreshed or updated)

    # ------------------------------------------------------------------
    # Apply contract (for Phase 3D-2 consumers)
    # ------------------------------------------------------------------

    async def build_apply_contract(
        self, user_id: int, run_id: int
    ) -> ApplyContract:
        """
        Return the safe metadata bundle Phase 3D-2 needs to run terraform apply.

        Only callable for APPLYING runs.
        """
        run = await self._get_run_for_user(user_id, run_id)
        if run.status != IacRemediationRunStatus.APPLYING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": "Run must be in APPLYING state to retrieve apply contract.",
                },
            )
        if not run.merged_commit_sha:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": "merged_commit_sha is required but missing.",
                },
            )
        return ApplyContract(
            remediation_run_id=run.id,
            repository_identifier=run.repository_identifier or "",
            remediation_branch=run.remediation_branch or "",
            pull_request_number=run.pull_request_number or 0,
            planned_commit_sha=run.planned_commit_sha or "",
            merged_commit_sha=run.merged_commit_sha,
            aws_account_id=run.aws_account_id,
            terraform_binding_id=run.terraform_binding_id,
            rule_id=run.rule_id,
            terraform_address=run.terraform_address or "",
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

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
    def _require_pr_metadata(run: IacRemediationRun) -> None:
        if not run.pull_request_number:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": "Pull request metadata is missing for this run.",
                },
            )

    @staticmethod
    def _verify_repository_matches(run: IacRemediationRun, binding) -> None:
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
