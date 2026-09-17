"""
IaC remediation apply-result service (Phase 3D-2A).

Handles GitHub Actions → CloudNova callback after Terraform plan/apply.

Workflow executed by GitHub Actions (not by CloudNova):
  APPLYING
    → GitHub Actions workflow checks out merged_commit_sha
    → terraform init / terraform plan   (Phase 3D-2A — dry-run only)
    → GitHub Actions POSTs apply result to /api/v1/terraform/remediation-runs/{id}/apply-result
    → CloudNova verifies GitHub OIDC token
    → CloudNova validates claims (repository, commit SHA, workflow)
    → APPLYING → APPLIED | FAILED

Security model:
  - The callback endpoint is authenticated via GitHub Actions OIDC token (RS256 JWT).
  - No static secrets are stored in GitHub repositories.
  - The OIDC token is verified against GitHub's published JWKS.
  - Repository, commit SHA, and workflow identity are validated against trusted DB state.
  - No Terraform state, plan JSON, secrets, or AWS credentials are persisted.
  - Row locking prevents concurrent apply initiations.

Does NOT:
  - Run terraform apply against AWS.
  - Store Terraform state.
  - Store full Terraform stdout/stderr.
  - Merge PRs.
  - Modify AWS resources.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.github.errors import GitHubError
from app.integrations.github.oidc_verifier import GitHubOidcClaims, GitHubOidcVerifier
from app.models.enums import AuditAction, IacRemediationRunStatus
from app.models.iac_remediation_run import IacRemediationRun
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.iac_remediation_run_repository import IacRemediationRunRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.iac_remediation import (
    IacRemediationApplyExecutionContextResponse,
    IacRemediationRunResponse,
)
from app.services.audit_service import AuditService
from app.services.iac_remediation_state_machine import assert_iac_remediation_transition

# Maximum length for a sanitized apply summary stored in the DB.
# We deliberately truncate to avoid storing large logs that may contain secrets.
_MAX_SUMMARY_CHARS = 4_000

# Allowed characters in a sanitized apply summary (no ANSI, no credentials pattern).
_SAFE_SUMMARY_RE = re.compile(r"[^\x20-\x7E\n\r\t]")

# Workflow filename that must appear in the OIDC token's workflow_ref claim.
# Prevents arbitrary workflows in the same repository from calling this endpoint.
CLOUDNOVA_APPLY_WORKFLOW = "cloudnova-remediation-apply.yml"
CLOUDNOVA_REMEDIATION_ENVIRONMENT = "cloudnova-remediation"
SUPPORTED_APPLY_RULE_ID = "ebs_gp2_to_gp3"


@dataclass(frozen=True)
class ApplyResultPayload:
    """
    Safe payload sent by the GitHub Actions apply workflow.

    The workflow sends ONLY non-sensitive result metadata.
    No Terraform state, plan JSON, or AWS credentials.
    """

    success: bool
    # A short, sanitized summary line (e.g. "Plan: 1 to change"). Truncated server-side.
    summary: Optional[str] = None
    # The commit SHA the workflow actually checked out and applied against.
    # Must match the run's merged_commit_sha; validated server-side.
    applied_commit_sha: Optional[str] = None
    # Error code for FAILED outcomes (e.g. "plan_failed", "init_failed").
    error_code: Optional[str] = None
    # Short error message (sanitized / truncated server-side).
    error_message: Optional[str] = None


class IacRemediationApplyService:
    """
    Process GitHub Actions apply-result callbacks and advance the run state.

    APPLYING → APPLIED  (success=True, commit/repo integrity passes)
    APPLYING → FAILED   (success=False, or integrity check fails)

    Authentication is performed via GitHub Actions OIDC token verification.
    No user session is required for callbacks; the OIDC token IS the auth.
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        oidc_verifier: Optional[GitHubOidcVerifier] = None,
    ) -> None:
        self.session = session
        self._oidc_verifier = oidc_verifier or GitHubOidcVerifier()

        self.run_repo = IacRemediationRunRepository(session)
        self.accounts_repo = AWSAccountRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.audit_service = AuditService(session)

    # ------------------------------------------------------------------
    # Public: apply execution context (GitHub Actions, OIDC)
    # ------------------------------------------------------------------

    async def get_apply_execution_context(
        self,
        run_id: int,
        oidc_token: str,
    ) -> IacRemediationApplyExecutionContextResponse:
        claims = await self._verify_oidc_token(oidc_token)
        run = await self._get_run_for_callback(run_id)
        self._require_applying(run)
        self._validate_oidc_claims_against_run(claims, run)
        self._require_supported_rule(run)

        binding = await self.binding_repo.get_by_id(run.terraform_binding_id)
        if binding is None or not binding.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "terraform_binding_unavailable",
                    "message": "Terraform binding is not available.",
                },
            )
        if binding.aws_account_id != run.aws_account_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "binding_account_mismatch",
                    "message": "Terraform binding AWS account mismatch.",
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

        account = await self.accounts_repo.get_by_id(run.aws_account_id)
        aws_region = account.default_region if account else "us-east-1"

        return IacRemediationApplyExecutionContextResponse(
            remediation_run_id=run.id,
            repository_identifier=run.repository_identifier or "",
            apply_role_arn=binding.apply_role_arn,
            aws_region=aws_region,
            terraform_root_path=binding.terraform_root_path or "",
            rule_id=run.rule_id,
            terraform_address=run.terraform_address or "",
            merged_commit_sha=run.merged_commit_sha or "",
        )

    # ------------------------------------------------------------------
    # Public: receive apply result from GitHub Actions
    # ------------------------------------------------------------------

    async def report_apply_result(
        self,
        run_id: int,
        oidc_token: str,
        payload: ApplyResultPayload,
    ) -> IacRemediationRunResponse:
        """
        Process a GitHub Actions apply-result callback.

        1. Verify OIDC token (signature, expiry, iss, aud).
        2. Fetch the remediation run from DB.
        3. Validate OIDC claims against trusted DB state:
           - token.repository == run.repository_identifier
           - token.sha       == run.merged_commit_sha
           - token.workflow  contains CLOUDNOVA_APPLY_WORKFLOW
        4. Validate payload.applied_commit_sha == run.merged_commit_sha.
        5. Acquire row lock and validate APPLYING state.
        6. Transition APPLYING → APPLIED | FAILED.
        7. Persist safe apply metadata.
        8. Emit audit event.
        9. Return updated run response.

        Idempotent: if the run is already APPLIED or FAILED, return it unchanged.
        """
        # Step 1: verify OIDC token first — reject before any DB access.
        claims = await self._verify_oidc_token(oidc_token)

        # Step 2: fetch run (no user-ownership check — auth is via OIDC token).
        run = await self._get_run_for_callback(run_id)

        # Idempotency: already terminal.
        if run.status in (IacRemediationRunStatus.APPLIED, IacRemediationRunStatus.FAILED):
            return IacRemediationRunResponse.model_validate(run)

        if run.status != IacRemediationRunStatus.APPLYING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "apply-result callbacks require the run to be in APPLYING state."
                    ),
                },
            )

        # Step 3: validate OIDC claims against trusted DB state.
        self._validate_oidc_claims_against_run(claims, run)
        self._require_supported_rule(run)

        # Step 4: validate payload commit SHA.
        self._validate_payload_commit_sha(payload, run)

        # Step 5: acquire row lock and re-validate state to prevent races.
        locked = await self.run_repo.get_by_id_locked(run_id)
        if locked is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": "run_not_found", "message": "Remediation run not found."},
            )

        if locked.status in (IacRemediationRunStatus.APPLIED, IacRemediationRunStatus.FAILED):
            # Another concurrent callback already resolved the run.
            return IacRemediationRunResponse.model_validate(locked)

        if locked.status != IacRemediationRunStatus.APPLYING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": "Run state changed unexpectedly; cannot record apply result.",
                },
            )

        # Step 6+7: transition and persist safe metadata.
        now = datetime.now(timezone.utc)
        if payload.success:
            new_status = IacRemediationRunStatus.APPLIED
            assert_iac_remediation_transition(IacRemediationRunStatus.APPLYING, new_status)
            update_data = {
                "status": new_status,
                "apply_completed_at": now,
                "applied_commit_sha": (payload.applied_commit_sha or "")[:64] or None,
                "apply_summary": self._sanitize_summary(payload.summary),
                "error_code": None,
                "error_message": None,
            }
            audit_action = AuditAction.IAC_REMEDIATION_APPLY_COMPLETED
        else:
            new_status = IacRemediationRunStatus.FAILED
            assert_iac_remediation_transition(IacRemediationRunStatus.APPLYING, new_status)
            update_data = {
                "status": new_status,
                "apply_completed_at": now,
                "applied_commit_sha": (payload.applied_commit_sha or "")[:64] or None,
                "apply_summary": self._sanitize_summary(payload.summary),
                "error_code": (payload.error_code or "apply_failed")[:64],
                "error_message": self._sanitize_summary(payload.error_message),
            }
            audit_action = AuditAction.IAC_REMEDIATION_APPLY_FAILED

        updated = await self.run_repo.update(run_id, update_data)

        # Step 8: audit (no secrets, no token, no state).
        await self.audit_service.log(
            user_id=None,  # callback is from GitHub Actions, not a user session
            action=audit_action,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "success": payload.success,
                "applied_commit_sha": (payload.applied_commit_sha or "")[:12],
                "repository": run.repository_identifier,
                "rule_id": run.rule_id,
                "github_actions_run_id": claims.run_id,
                "github_actor": claims.actor,
            },
        )
        await self.audit_service.log(
            user_id=None,
            action=AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "previous_status": IacRemediationRunStatus.APPLYING.value,
                "status": new_status.value,
            },
        )

        return IacRemediationRunResponse.model_validate(updated)

    async def mark_apply_started(self, run_id: int, oidc_token: str) -> IacRemediationRunResponse:
        """
        Optional: GitHub Actions can call this at workflow start to record apply_started_at.

        Validates OIDC token but does NOT transition state (run must already be APPLYING).
        Idempotent: safe to call multiple times.
        """
        claims = await self._verify_oidc_token(oidc_token)

        run = await self._get_run_for_callback(run_id)

        if run.status != IacRemediationRunStatus.APPLYING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "apply-started notification requires the run to be in APPLYING state."
                    ),
                },
            )

        self._validate_oidc_claims_against_run(claims, run)

        now = datetime.now(timezone.utc)
        # Only set apply_started_at if not already set (idempotent).
        if run.apply_started_at is None:
            updated = await self.run_repo.update(run_id, {"apply_started_at": now})
        else:
            updated = run

        await self.audit_service.log(
            user_id=None,
            action=AuditAction.IAC_REMEDIATION_APPLY_STARTED,
            target_type="iac_remediation_run",
            target_id=run_id,
            details={
                "repository": run.repository_identifier,
                "merged_commit_sha": (run.merged_commit_sha or "")[:12],
                "github_actions_run_id": claims.run_id,
                "github_actor": claims.actor,
            },
        )

        return IacRemediationRunResponse.model_validate(updated)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _verify_oidc_token(self, oidc_token: str) -> GitHubOidcClaims:
        try:
            return await self._oidc_verifier.verify(oidc_token)
        except GitHubError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error_code": exc.code, "message": str(exc)},
            ) from exc

    async def _get_run_for_callback(self, run_id: int) -> IacRemediationRun:
        run = await self.run_repo.get_by_id(run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error_code": "run_not_found", "message": "Remediation run not found."},
            )
        return run

    @staticmethod
    def _require_applying(run: IacRemediationRun) -> None:
        if run.status != IacRemediationRunStatus.APPLYING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "invalid_remediation_state",
                    "message": (
                        f"Run is in '{run.status.value}' state; "
                        "expected APPLYING for apply workflow callbacks."
                    ),
                },
            )

    @staticmethod
    def _require_supported_rule(run: IacRemediationRun) -> None:
        if run.rule_id != SUPPORTED_APPLY_RULE_ID:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "unsupported_apply_rule",
                    "message": f"Apply is only supported for rule '{SUPPORTED_APPLY_RULE_ID}'.",
                },
            )

    def _validate_oidc_claims_against_run(
        self, claims: GitHubOidcClaims, run: IacRemediationRun
    ) -> None:
        """
        Validate that the OIDC token's claims match the trusted DB state.

        Cross-account isolation: the token's repository must exactly match the
        run's repository_identifier (stored at PR-creation time, not supplied by
        the caller). The caller cannot substitute a different repository.
        """
        # 1. Repository claim must match the run's trusted repository_identifier.
        if run.repository_identifier and claims.repository != run.repository_identifier:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "oidc_repository_mismatch",
                    "message": (
                        "OIDC token repository claim does not match the remediation run's "
                        "repository. Cross-repository apply is not permitted."
                    ),
                },
            )

        # 2. Commit SHA claim must match the run's merged_commit_sha.
        if run.merged_commit_sha and claims.sha != run.merged_commit_sha:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "oidc_sha_mismatch",
                    "message": (
                        "OIDC token commit SHA does not match the merged commit SHA for this run. "
                        "Apply must target the exact approved and merged commit."
                    ),
                },
            )

        if claims.event_name and claims.event_name != "workflow_dispatch":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "oidc_event_mismatch",
                    "message": "OIDC token event_name must be workflow_dispatch.",
                },
            )

        env_marker = f":environment:{CLOUDNOVA_REMEDIATION_ENVIRONMENT}"
        if env_marker not in claims.sub and claims.environment != CLOUDNOVA_REMEDIATION_ENVIRONMENT:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "oidc_environment_mismatch",
                    "message": (
                        f"OIDC token must originate from environment "
                        f"'{CLOUDNOVA_REMEDIATION_ENVIRONMENT}'."
                    ),
                },
            )

        # 3. Workflow must be the CloudNova apply workflow.
        if CLOUDNOVA_APPLY_WORKFLOW not in claims.workflow_ref:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "oidc_workflow_mismatch",
                    "message": (
                        f"OIDC token workflow_ref does not reference the CloudNova apply "
                        f"workflow '{CLOUDNOVA_APPLY_WORKFLOW}'. Arbitrary workflows cannot "
                        f"submit apply results."
                    ),
                },
            )

    @staticmethod
    def _validate_payload_commit_sha(
        payload: ApplyResultPayload, run: IacRemediationRun
    ) -> None:
        """
        Validate that payload.applied_commit_sha matches the run's merged_commit_sha.

        This is a defence-in-depth check: the OIDC token SHA already validated this,
        but a misconfigured workflow might report a different SHA in the body.
        """
        if not payload.applied_commit_sha:
            # Not provided — skip (OIDC token sha was already validated).
            return
        if run.merged_commit_sha and payload.applied_commit_sha != run.merged_commit_sha:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "error_code": "commit_sha_mismatch",
                    "message": (
                        "Payload applied_commit_sha does not match the run's merged_commit_sha. "
                        "Apply must target the exact approved commit."
                    ),
                },
            )

    @staticmethod
    def _sanitize_summary(text: Optional[str]) -> Optional[str]:
        """
        Sanitize a Terraform summary line for safe storage.

        - Strip non-printable characters (ANSI escape sequences, null bytes, etc.).
        - Truncate to _MAX_SUMMARY_CHARS to avoid storing large logs.
        - Returns None if the result is empty.

        We do NOT store full Terraform stdout/stderr.
        """
        if not text:
            return None
        cleaned = _SAFE_SUMMARY_RE.sub("", text)
        cleaned = cleaned[:_MAX_SUMMARY_CHARS]
        return cleaned.strip() or None
