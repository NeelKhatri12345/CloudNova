"""
IacRemediationPrService — Phase 3B-2.

Orchestrates GitHub write operations for a GENERATING IacRemediationRun:
  branch creation → file commit → PR creation → GENERATING → PR_CREATED.

NO Terraform plan/apply, NO PR merge, NO AWS mutation.
"""
from __future__ import annotations

import textwrap
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.integrations.github.auth import GitHubAppCredentials
from app.integrations.github.client import GitHubClient
from app.integrations.github.errors import GitHubError
from app.integrations.github.paths import (
    build_repo_file_path,
    make_remediation_branch_name,
    normalize_repo_relative_path,
    validate_branch_name,
)
from app.models.enums import AuditAction, IacRemediationRunStatus
from app.models.iac_remediation_run import IacRemediationRun
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.iac_remediation_run_repository import IacRemediationRunRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.iac_remediation import IacRemediationRunResponse
from app.schemas.terraform import TerraformChangeGenerationRequest
from app.services.audit_service import AuditService
from app.services.iac_remediation_state_machine import assert_iac_remediation_transition
from app.services.terraform_change_generation_service import TerraformChangeGenerationService


class IacRemediationPrService:
    """Drives a GENERATING run through GitHub branch/commit/PR creation to PR_CREATED."""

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
        self.change_service = TerraformChangeGenerationService(session)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    async def create_pr(self, user_id: int, run_id: int) -> IacRemediationRunResponse:
        """
        For an eligible GENERATING run:
          1. Generate the Terraform change.
          2. Create a remediation branch.
          3. Commit the changed Terraform file.
          4. Create a PR.
          5. Transition GENERATING → PR_CREATED (or GENERATING → FAILED on error).

        Caller provides only user_id + run_id. Repository / branch / file path come
        exclusively from the binding and change-generation result.
        """
        run = await self._get_run_for_user(user_id, run_id)

        # ── Idempotency guard ───────────────────────────────────────────
        if run.pull_request_number is not None:
            return IacRemediationRunResponse.model_validate(run)

        # ── State guard ─────────────────────────────────────────────────
        if run.status != IacRemediationRunStatus.GENERATING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "only GENERATING runs can initiate PR creation."
                    ),
                },
            )

        try:
            return await self._do_create_pr(user_id, run)
        except HTTPException:
            raise
        except Exception as exc:
            # Unexpected — fail the run and re-raise.
            await self._fail_run(run.id, "github_pr_creation_failed", str(exc))
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "error_code": "github_pr_creation_failed",
                    "message": "An unexpected error occurred during PR creation.",
                },
            )

    # ------------------------------------------------------------------
    # Orchestration (internal)
    # ------------------------------------------------------------------

    async def _do_create_pr(
        self,
        user_id: int,
        run: IacRemediationRun,
    ) -> IacRemediationRunResponse:
        binding = await self.binding_repo.get_by_id(run.terraform_binding_id)
        if binding is None or not binding.is_enabled:
            raise await self._fail_and_raise(
                run.id,
                "terraform_binding_unavailable",
                "Terraform binding is not available.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        if not binding.github_installation_id:
            raise await self._fail_and_raise(
                run.id,
                "github_authentication_failed",
                "GitHub App installation is not configured for this binding.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        if not binding.repository_identifier:
            raise await self._fail_and_raise(
                run.id,
                "github_repository_not_found",
                "Repository identifier is not configured for this binding.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        installation_id = int(binding.github_installation_id)
        repo_id = binding.repository_identifier
        base_branch = (binding.default_branch or "main").strip()

        # ── 1. Generate Terraform change ─────────────────────────────────
        change_req = TerraformChangeGenerationRequest(
            aws_account_id=run.aws_account_id,
            resource_id=run.resource_id,
            resource_type=run.resource_type,
            rule_id=run.rule_id,
        )
        try:
            change = await self.change_service.generate_change(user_id, change_req)
        except Exception as exc:
            raise await self._fail_and_raise(
                run.id,
                "terraform_change_generation_failed",
                f"Change generation raised an unexpected error: {exc}",
                status.HTTP_502_BAD_GATEWAY,
            )

        if not change.success or not change.patched_file_relative_path or not change.patched_file_content:
            raise await self._fail_and_raise(
                run.id,
                "terraform_change_generation_failed",
                f"Terraform change generation did not produce a patchable file: {change.reason}",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # patched_file_relative_path is relative to the Terraform root.
        # Build the full repo-relative path for GitHub.
        try:
            repo_file_path = build_repo_file_path(
                binding.terraform_root_path or "",
                change.patched_file_relative_path,
            )
        except GitHubError as exc:
            raise await self._fail_and_raise(
                run.id,
                exc.code or "github_commit_failed",
                f"Invalid Terraform file path: {exc}",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # ── 2. Branch name ────────────────────────────────────────────────
        approval_id = run.approval_request_id
        branch_name = make_remediation_branch_name(approval_id, run.rule_id)
        try:
            validate_branch_name(branch_name)
        except GitHubError as exc:
            raise await self._fail_and_raise(
                run.id,
                "github_branch_creation_failed",
                str(exc),
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        client = self._build_github_client()
        try:
            # ── 3. Resolve base branch SHA ────────────────────────────────
            try:
                base_sha = await client.get_branch_sha(repo_id, base_branch, installation_id)
            except GitHubError as exc:
                raise await self._fail_and_raise(
                    run.id,
                    exc.code or "github_branch_creation_failed",
                    f"Could not resolve base branch '{base_branch}': {exc}",
                    status.HTTP_502_BAD_GATEWAY,
                )

            # ── 4. Create remediation branch ──────────────────────────────
            try:
                await client.create_branch(repo_id, branch_name, base_sha, installation_id)
            except GitHubError as exc:
                raise await self._fail_and_raise(
                    run.id,
                    exc.code or "github_branch_creation_failed",
                    f"Branch creation failed: {exc}",
                    status.HTTP_502_BAD_GATEWAY,
                )

            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.IAC_REMEDIATION_BRANCH_CREATED,
                target_type="iac_remediation_run",
                target_id=run.id,
                details={
                    "branch": branch_name,
                    "base_sha": base_sha[:12],  # short SHA for audit readability
                    "repository": repo_id,
                },
            )

            # ── 5. Get current file SHA (required for update) ─────────────
            try:
                current_file_sha = await client.get_file_sha(
                    repo_id, repo_file_path, branch_name, installation_id
                )
            except GitHubError as exc:
                raise await self._fail_and_raise(
                    run.id,
                    exc.code or "github_commit_failed",
                    f"Could not resolve current file SHA for '{repo_file_path}': {exc}",
                    status.HTTP_502_BAD_GATEWAY,
                )

            # ── 6. Commit the single changed file ─────────────────────────
            commit_message = (
                f"CloudNova remediation: {run.rule_id} on {run.resource_id}\n\n"
                f"Approval ID: {approval_id}\n"
                f"Terraform address: {run.terraform_address or 'unknown'}\n"
                f"Generated by CloudNova."
            )
            try:
                commit_sha = await client.create_or_update_file(
                    repo_id,
                    repo_file_path,
                    commit_message,
                    change.patched_file_content,
                    branch_name,
                    installation_id,
                    current_sha=current_file_sha,
                )
            except GitHubError as exc:
                raise await self._fail_and_raise(
                    run.id,
                    exc.code or "github_commit_failed",
                    f"Commit failed: {exc}",
                    status.HTTP_502_BAD_GATEWAY,
                )

            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.IAC_REMEDIATION_COMMIT_CREATED,
                target_type="iac_remediation_run",
                target_id=run.id,
                details={
                    "commit_sha": commit_sha[:12],
                    "file_path": repo_file_path,
                    "repository": repo_id,
                },
            )

            # ── 7. Create PR ──────────────────────────────────────────────
            pr_title = f"CloudNova remediation: {run.rule_id} {run.resource_id}"
            pr_body = _build_pr_body(run, change.unified_diff)
            try:
                pr_number, pr_url = await client.create_pull_request(
                    repo_id,
                    pr_title,
                    pr_body,
                    branch_name,
                    base_branch,
                    installation_id,
                )
            except GitHubError as exc:
                raise await self._fail_and_raise(
                    run.id,
                    exc.code or "github_pr_creation_failed",
                    f"PR creation failed: {exc}",
                    status.HTTP_502_BAD_GATEWAY,
                )

            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.IAC_REMEDIATION_PR_CREATED,
                target_type="iac_remediation_run",
                target_id=run.id,
                details={
                    "pr_number": pr_number,
                    "pr_url": pr_url,
                    "repository": repo_id,
                    "branch": branch_name,
                    "base_branch": base_branch,
                },
            )

            # ── 8. Persist PR metadata + transition state ─────────────────
            locked = await self.run_repo.get_by_id_locked(run.id)
            if locked is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")

            assert_iac_remediation_transition(locked.status, IacRemediationRunStatus.PR_CREATED)

            updated = await self.run_repo.update(
                run.id,
                {
                    "status": IacRemediationRunStatus.PR_CREATED,
                    "remediation_branch": branch_name,
                    "commit_sha": commit_sha,
                    "pull_request_number": pr_number,
                    "pull_request_url": pr_url,
                    "error_code": None,
                    "error_message": None,
                },
            )
            if updated is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")

            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
                target_type="iac_remediation_run",
                target_id=run.id,
                details={
                    "previous_status": IacRemediationRunStatus.GENERATING.value,
                    "status": IacRemediationRunStatus.PR_CREATED.value,
                },
            )

            return IacRemediationRunResponse.model_validate(updated)

        finally:
            if self._github_client_override is None:
                await client.close()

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

    async def _fail_run(
        self,
        run_id: int,
        error_code: str,
        error_message: str,
    ) -> None:
        """Attempt GENERATING→FAILED transition; tolerates if already terminal."""
        try:
            locked = await self.run_repo.get_by_id_locked(run_id)
            if locked is None:
                return
            if locked.status != IacRemediationRunStatus.GENERATING:
                return
            assert_iac_remediation_transition(locked.status, IacRemediationRunStatus.FAILED)
            await self.run_repo.update(
                run_id,
                {
                    "status": IacRemediationRunStatus.FAILED,
                    "error_code": error_code[:64],
                    "error_message": error_message[:1024],
                },
            )
        except Exception:  # noqa: BLE001
            pass  # Best-effort; caller will surface the original error.

    async def _fail_and_raise(
        self,
        run_id: int,
        error_code: str,
        message: str,
        http_status: int,
    ) -> HTTPException:
        await self._fail_run(run_id, error_code, message)
        return HTTPException(
            status_code=http_status,
            detail={"error_code": error_code, "message": message},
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


# ------------------------------------------------------------------
# PR body builder (safe metadata only — no secrets/tokens/state)
# ------------------------------------------------------------------

def _build_pr_body(run: IacRemediationRun, unified_diff: Optional[str]) -> str:
    lines = [
        "## CloudNova Automated Remediation",
        "",
        f"**Rule:** `{run.rule_id}`  ",
        f"**Resource ID:** `{run.resource_id}`  ",
        f"**Resource Type:** `{run.resource_type}`  ",
    ]
    if run.terraform_address:
        lines.append(f"**Terraform address:** `{run.terraform_address}`  ")
    lines += [
        f"**CloudNova Approval ID:** {run.approval_request_id}  ",
        "",
        "---",
        "",
        "This pull request was created automatically by CloudNova based on an approved "
        "optimization recommendation. It contains **only** the Terraform source change "
        "required to apply the remediation.",
        "",
        "> ⚠️ Review the diff carefully before merging. "
        "CloudNova does not merge this PR automatically.",
    ]
    if unified_diff:
        diff_preview = textwrap.shorten(unified_diff, width=3000, placeholder="\n... (truncated)")
        lines += ["", "### Proposed diff", "", "```diff", diff_preview, "```"]
    return "\n".join(lines)
