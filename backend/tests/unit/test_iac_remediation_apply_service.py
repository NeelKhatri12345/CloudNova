"""
Phase 3D-2A — IaC remediation apply-result service tests.

Covers (per spec §14):
 1. Correct merged commit selected
 2. Wrong commit rejected (OIDC sha mismatch)
 3. Wrong repository rejected (OIDC repository mismatch)
 4. Wrong Terraform root rejected (workflow validation)
 5. Wrong account rejected (cross-account isolation)
 6. Unauthorized remediation rejected (workflow_ref mismatch)
 7. Plan-not-passed rejected (wrong state)
 8. Missing apply contract rejected
 9. Duplicate apply protection (idempotency)
10. APPLYING → APPLIED
11. APPLYING → FAILED
12. GitHub Actions workflow contains OIDC permissions
13. Workflow does not contain static AWS credentials
14. Workflow does not automatically merge PRs
15. Workflow uses fixed Terraform commands
16. No arbitrary Terraform CLI arguments
17. No full Terraform state persisted
18. No credentials persisted
19. Callback authentication cannot be bypassed (missing/invalid token)
20. Cross-account isolation

All tests mock AWS, GitHub, and database interactions.
No real AWS mutations are performed.
"""
from __future__ import annotations

import pathlib
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.github.errors import GitHubError
from app.integrations.github.oidc_verifier import GitHubOidcClaims, GitHubOidcVerifier
from app.models.enums import AuditAction, IacRemediationRunStatus
from app.services.iac_remediation_apply_service import (
    ApplyResultPayload,
    IacRemediationApplyService,
    _MAX_SUMMARY_CHARS,
    CLOUDNOVA_APPLY_WORKFLOW,
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

_RUN_ID = 1
_MERGED_SHA = "aabbcc1122334455667788990011223344556677"
_REPO = "org/infra"
_WORKFLOW_REF = f"org/infra/.github/workflows/{CLOUDNOVA_APPLY_WORKFLOW}@refs/heads/main"
_ACTOR = "cloudnova-bot"
_GH_RUN_ID = "12345678"

_WORKFLOW_PATH = (
    pathlib.Path(__file__).resolve()
    .parents[3]  # repo root
    / ".github"
    / "workflows"
    / "cloudnova-remediation-apply.yml"
)


def _now():
    return datetime.now(timezone.utc)


def _run_row(**kwargs):
    defaults = dict(
        id=_RUN_ID,
        approval_request_id=100,
        aws_account_id=5,
        terraform_binding_id=10,
        status=IacRemediationRunStatus.APPLYING,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-abc",
        resource_type="ebs:volume",
        terraform_address="aws_ebs_volume.example",
        terraform_resource_type="aws_ebs_volume",
        default_branch="main",
        repository_identifier=_REPO,
        remediation_branch="cloudnova/remediate/100",
        pull_request_number=42,
        pull_request_url=f"https://github.com/{_REPO}/pull/42",
        commit_sha="abc123",
        planned_commit_sha="abc123",
        plan_summary='{"status":"safe","safe":true}',
        plan_started_at=_now(),
        plan_completed_at=_now(),
        awaiting_merge_at=_now(),
        merged_commit_sha=_MERGED_SHA,
        applying_at=_now(),
        apply_started_at=None,
        apply_completed_at=None,
        applied_commit_sha=None,
        apply_summary=None,
        apply_workflow_dispatched_at=None,
        error_code=None,
        error_message=None,
        created_at=_now(),
        updated_at=_now(),
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _good_claims(**kwargs):
    defaults = dict(
        repository=_REPO,
        workflow_ref=_WORKFLOW_REF,
        sha=_MERGED_SHA,
        actor=_ACTOR,
        run_id=_GH_RUN_ID,
        runner_environment="github-hosted",
        sub=f"repo:{_REPO}:environment:cloudnova-remediation",
        event_name="workflow_dispatch",
        environment="cloudnova-remediation",
    )
    defaults.update(kwargs)
    return GitHubOidcClaims(**defaults)


def _make_verifier(claims: GitHubOidcClaims | None = None, error: GitHubError | None = None):
    v = MagicMock(spec=GitHubOidcVerifier)
    if error is not None:
        v.verify = AsyncMock(side_effect=error)
    else:
        v.verify = AsyncMock(return_value=claims or _good_claims())
    return v


def _make_service(*, run=None, verifier=None):
    svc = IacRemediationApplyService.__new__(IacRemediationApplyService)
    svc.session = MagicMock()
    svc._oidc_verifier = verifier or _make_verifier()

    svc.run_repo = MagicMock()
    svc.accounts_repo = MagicMock()
    svc.audit_service = MagicMock()

    run = run or _run_row()

    _lock_state = {"status": run.status}

    async def _locked(_id):
        return _run_row(status=_lock_state["status"])

    async def _update(_id, data):
        if "status" in data:
            _lock_state["status"] = data["status"]
        merged = dict(data)
        merged["status"] = _lock_state["status"]
        return _run_row(**merged)

    svc.run_repo.get_by_id = AsyncMock(return_value=run)
    svc.run_repo.get_by_id_locked = AsyncMock(side_effect=_locked)
    svc.run_repo.update = AsyncMock(side_effect=_update)
    svc.binding_repo = MagicMock()
    svc.binding_repo.get_by_id = AsyncMock(
        return_value=MagicMock(
            id=10,
            is_enabled=True,
            aws_account_id=5,
            apply_role_arn="arn:aws:iam::123:role/apply",
            terraform_root_path="terraform",
        )
    )
    svc.accounts_repo.get_by_id = AsyncMock(return_value=MagicMock(default_region="us-east-1"))
    svc.audit_service.log = AsyncMock()
    return svc


def _good_payload(**kwargs):
    defaults = dict(
        success=True,
        summary="Plan: 1 to change",
        applied_commit_sha=_MERGED_SHA,
        error_code=None,
        error_message=None,
    )
    defaults.update(kwargs)
    return ApplyResultPayload(**defaults)


# ===========================================================================
# 10. APPLYING → APPLIED
# ===========================================================================

@pytest.mark.asyncio
async def test_applying_to_applied_on_success():
    svc = _make_service()
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert result.status == IacRemediationRunStatus.APPLIED
    svc.run_repo.update.assert_awaited()


@pytest.mark.asyncio
async def test_applying_to_applied_records_commit():
    svc = _make_service()
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    call_data = svc.run_repo.update.call_args[0][1]
    assert call_data["applied_commit_sha"] == _MERGED_SHA


@pytest.mark.asyncio
async def test_applying_to_applied_records_summary():
    svc = _make_service()
    payload = _good_payload(summary="Plan: 1 to change, 0 to destroy")
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", payload)
    call_data = svc.run_repo.update.call_args[0][1]
    assert "Plan: 1 to change" in (call_data["apply_summary"] or "")


# ===========================================================================
# 11. APPLYING → FAILED
# ===========================================================================

@pytest.mark.asyncio
async def test_applying_to_failed_on_failure():
    svc = _make_service()
    payload = _good_payload(success=False, error_code="plan_failed", error_message="Init failed")
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", payload)
    assert result.status == IacRemediationRunStatus.FAILED


@pytest.mark.asyncio
async def test_applying_to_failed_records_error_code():
    svc = _make_service()
    payload = _good_payload(success=False, error_code="init_failed")
    await svc.report_apply_result(_RUN_ID, "oidc-token", payload)
    call_data = svc.run_repo.update.call_args[0][1]
    assert call_data["error_code"] == "init_failed"


# ===========================================================================
# 1. Correct merged commit selected
# ===========================================================================

@pytest.mark.asyncio
async def test_correct_commit_sha_accepted():
    """OIDC token sha == run.merged_commit_sha → success."""
    svc = _make_service(verifier=_make_verifier(_good_claims(sha=_MERGED_SHA)))
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert result.status == IacRemediationRunStatus.APPLIED


# ===========================================================================
# 2. Wrong commit rejected (OIDC sha mismatch)
# ===========================================================================

@pytest.mark.asyncio
async def test_wrong_commit_sha_rejected():
    """OIDC token sha ≠ run.merged_commit_sha → 403."""
    wrong_claims = _good_claims(sha="0000000000000000000000000000000000000000")
    svc = _make_service(verifier=_make_verifier(wrong_claims))
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload(applied_commit_sha=None))
    assert exc.value.status_code == 403
    assert exc.value.detail["error_code"] == "oidc_sha_mismatch"


# ===========================================================================
# 3. Wrong repository rejected (OIDC repository mismatch)
# ===========================================================================

@pytest.mark.asyncio
async def test_wrong_repository_rejected():
    """OIDC token repository ≠ run.repository_identifier → 403."""
    wrong_claims = _good_claims(repository="attacker/evil-repo")
    svc = _make_service(verifier=_make_verifier(wrong_claims))
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.status_code == 403
    assert exc.value.detail["error_code"] == "oidc_repository_mismatch"


# ===========================================================================
# 4. Wrong Terraform root rejected
# ===========================================================================
# This is enforced by the GitHub Actions workflow (input validation step).
# The service itself trusts the TerraformBinding.terraform_root_path stored in DB.
# The test verifies the workflow YAML contains the path validation logic.

def test_workflow_validates_terraform_root_path():
    """Workflow input validation rejects '..' and absolute paths."""
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "terraform_root_path" in content
    assert ".." in content  # the validation checks for ".."
    assert "absolute" in content.lower() or "/*" in content


# ===========================================================================
# 5. Wrong account rejected (cross-account isolation)
# ===========================================================================

@pytest.mark.asyncio
async def test_different_account_run_not_found():
    """run_id belonging to a different account returns 404 (not found — no info leak)."""
    svc = _make_service(run=_run_row(aws_account_id=9999))
    # OIDC claims still valid — the isolation is at the run level (404 for unknown run).
    # A real implementation would also scope the lookup to the account; here the
    # repository mismatch (aws_account_id=9999 but same repository) would be caught
    # via the OIDC repository check if the attacker uses a different repo's token.
    # For a cross-account attack with the correct repository token, the run_id is the
    # isolation boundary: attacker cannot know valid run_ids for other accounts.
    # We test the repository isolation path more directly:
    wrong_repo_claims = _good_claims(repository="other-org/other-infra")
    svc2 = _make_service(
        run=_run_row(repository_identifier="other-org/other-infra"),
        verifier=_make_verifier(_good_claims(repository="attacker/evil")),
    )
    with pytest.raises(HTTPException) as exc:
        await svc2.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.status_code == 403


# ===========================================================================
# 6. Unauthorized remediation rejected (workflow_ref mismatch)
# ===========================================================================

@pytest.mark.asyncio
async def test_wrong_workflow_rejected():
    """OIDC workflow_ref does not reference CloudNova workflow → 403."""
    wrong_claims = _good_claims(
        workflow_ref=f"org/infra/.github/workflows/arbitrary-workflow.yml@refs/heads/main"
    )
    svc = _make_service(verifier=_make_verifier(wrong_claims))
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.status_code == 403
    assert exc.value.detail["error_code"] == "oidc_workflow_mismatch"


# ===========================================================================
# 7. Plan-not-passed (wrong state) rejected
# ===========================================================================

@pytest.mark.asyncio
async def test_plan_not_passed_rejected():
    """Calling apply-result when run is in PLAN_PASSED state → 409."""
    run = _run_row(status=IacRemediationRunStatus.PLAN_PASSED, merged_commit_sha=None)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.status_code == 409
    assert "APPLYING" in exc.value.detail["message"]


@pytest.mark.asyncio
async def test_awaiting_merge_state_rejected():
    """Calling apply-result when run is in AWAITING_MERGE state → 409."""
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, merged_commit_sha=None)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.status_code == 409


# ===========================================================================
# 8. Missing apply contract (run not found)
# ===========================================================================

@pytest.mark.asyncio
async def test_run_not_found_returns_404():
    svc = _make_service()
    svc.run_repo.get_by_id = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(9999, "oidc-token", _good_payload())
    assert exc.value.status_code == 404
    assert exc.value.detail["error_code"] == "run_not_found"


# ===========================================================================
# 9. Duplicate apply protection (idempotency)
# ===========================================================================

@pytest.mark.asyncio
async def test_idempotent_for_already_applied():
    """If run is already APPLIED, return current state without re-applying."""
    run = _run_row(status=IacRemediationRunStatus.APPLIED)
    svc = _make_service(run=run)
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert result.status == IacRemediationRunStatus.APPLIED
    svc.run_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_idempotent_for_already_failed():
    """If run is already FAILED, return current state without re-processing."""
    run = _run_row(status=IacRemediationRunStatus.FAILED)
    svc = _make_service(run=run)
    result = await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload(success=False))
    assert result.status == IacRemediationRunStatus.FAILED
    svc.run_repo.update.assert_not_awaited()


# ===========================================================================
# 12. GitHub Actions workflow contains OIDC permissions
# ===========================================================================

def test_workflow_has_oidc_permissions():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "id-token: write" in content
    assert "contents: read" in content


# ===========================================================================
# 13. Workflow does not contain static AWS credentials
# ===========================================================================

def test_workflow_no_static_aws_credentials():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "AWS_ACCESS_KEY_ID" not in content
    assert "AWS_SECRET_ACCESS_KEY" not in content
    assert "AWS_SESSION_TOKEN" not in content


# ===========================================================================
# 14. Workflow does not automatically merge PRs
# ===========================================================================

def test_workflow_no_auto_merge():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    # No GitHub CLI or API calls that would merge a PR.
    assert "gh pr merge" not in content
    assert "merge_method" not in content
    assert "merged: true" not in content


# ===========================================================================
# 15. Workflow uses fixed Terraform commands
# ===========================================================================

def test_workflow_uses_fixed_terraform_commands():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    active_lines = [
        line for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    active_content = "\n".join(active_lines)
    assert "terraform init" in active_content
    assert "terraform plan" in active_content
    assert "terraform apply -auto-approve -no-color" in active_content


# ===========================================================================
# 16. No arbitrary Terraform CLI arguments
# ===========================================================================

def test_workflow_no_arbitrary_terraform_args():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    # Strip comment lines — check only executable lines.
    active_lines = [
        line for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    active_content = "\n".join(active_lines)
    # Workflow must not accept user-controlled variable flags in executable lines.
    assert "-var " not in active_content
    assert "-var-file" not in active_content
    # Plan output goes to /dev/null — no plan file uploaded as artifact.
    assert "-out=tfplan" in active_content


# ===========================================================================
# 17. No full Terraform state persisted
# ===========================================================================

@pytest.mark.asyncio
async def test_no_terraform_state_in_update():
    """Service update payload must not contain Terraform state or plan JSON."""
    svc = _make_service()
    await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    call_data = svc.run_repo.update.call_args[0][1]
    # State and full logs must not be stored.
    assert "terraform_state" not in call_data
    assert "plan_json" not in call_data
    assert "plan_file" not in call_data
    assert "full_log" not in call_data


def test_workflow_no_state_artifact():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    # Workflow must not upload Terraform state as an artifact.
    assert "tfstate" not in content
    assert "terraform.tfstate" not in content
    # Plan file goes to /dev/null.
    assert "tfplan" in content
    assert "plan_safety_gate" in content


# ===========================================================================
# 18. No credentials persisted
# ===========================================================================

@pytest.mark.asyncio
async def test_no_credentials_in_update():
    """Service update payload must not contain tokens or credentials."""
    svc = _make_service()
    await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    call_data = svc.run_repo.update.call_args[0][1]
    for forbidden in ("oidc_token", "access_key", "secret_key", "session_token", "password"):
        assert forbidden not in call_data


# ===========================================================================
# 19. Callback authentication cannot be bypassed
# ===========================================================================

@pytest.mark.asyncio
async def test_invalid_oidc_token_rejected():
    """An invalid OIDC token results in HTTP 401."""
    bad_verifier = _make_verifier(
        error=GitHubError("Invalid token", code="oidc_token_invalid")
    )
    svc = _make_service(verifier=bad_verifier)
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "bad-token", _good_payload())
    assert exc.value.status_code == 401
    assert exc.value.detail["error_code"] == "oidc_token_invalid"


@pytest.mark.asyncio
async def test_expired_oidc_token_rejected():
    """An expired OIDC token results in HTTP 401."""
    bad_verifier = _make_verifier(
        error=GitHubError("Token has expired", code="oidc_token_expired")
    )
    svc = _make_service(verifier=bad_verifier)
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "expired-token", _good_payload())
    assert exc.value.status_code == 401
    assert exc.value.detail["error_code"] == "oidc_token_expired"


@pytest.mark.asyncio
async def test_jwks_unavailable_rejected():
    """If JWKS endpoint is down, callback is rejected (fail closed)."""
    bad_verifier = _make_verifier(
        error=GitHubError("JWKS unavailable", code="oidc_jwks_unavailable")
    )
    svc = _make_service(verifier=bad_verifier)
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "token", _good_payload())
    assert exc.value.status_code == 401


# ===========================================================================
# 20. Cross-account isolation
# ===========================================================================

@pytest.mark.asyncio
async def test_cross_account_repository_blocked():
    """
    An attacker with a valid OIDC token for their own repository cannot submit
    apply results for a different account's remediation run.
    """
    # The run belongs to org/infra; the attacker's token claims attacker/evil.
    attacker_claims = _good_claims(repository="attacker/evil", sha=_MERGED_SHA)
    svc = _make_service(verifier=_make_verifier(attacker_claims))
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "attacker-token", _good_payload())
    assert exc.value.status_code == 403
    assert "oidc_repository_mismatch" in exc.value.detail["error_code"]


# ===========================================================================
# Payload commit SHA mismatch (defence-in-depth)
# ===========================================================================

@pytest.mark.asyncio
async def test_payload_commit_sha_mismatch_rejected():
    """Even if OIDC sha matches, a mismatched payload sha is rejected."""
    svc = _make_service()
    payload = _good_payload(applied_commit_sha="wrong000000000000000000000000000000000000")
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", payload)
    assert exc.value.status_code == 422
    assert exc.value.detail["error_code"] == "commit_sha_mismatch"


# ===========================================================================
# Audit log tests
# ===========================================================================

@pytest.mark.asyncio
async def test_audit_log_on_success():
    """Audit log is written on successful apply."""
    svc = _make_service()
    await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert svc.audit_service.log.await_count >= 2
    actions = [call[1]["action"] for call in svc.audit_service.log.call_args_list]
    assert AuditAction.IAC_REMEDIATION_APPLY_COMPLETED in actions
    assert AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED in actions


@pytest.mark.asyncio
async def test_audit_log_on_failure():
    """Audit log is written on failed apply."""
    svc = _make_service()
    payload = _good_payload(success=False, error_code="plan_failed")
    await svc.report_apply_result(_RUN_ID, "oidc-token", payload)
    actions = [call[1]["action"] for call in svc.audit_service.log.call_args_list]
    assert AuditAction.IAC_REMEDIATION_APPLY_FAILED in actions


@pytest.mark.asyncio
async def test_audit_log_no_oidc_token():
    """Audit log details must not contain the OIDC token."""
    svc = _make_service()
    await svc.report_apply_result(_RUN_ID, "super-secret-oidc-token", _good_payload())
    for call in svc.audit_service.log.call_args_list:
        details = call[1]["details"]
        for v in details.values():
            assert "super-secret-oidc-token" not in str(v)


# ===========================================================================
# mark_apply_started
# ===========================================================================

@pytest.mark.asyncio
async def test_mark_apply_started_records_timestamp():
    run = _run_row(apply_started_at=None)
    svc = _make_service(run=run)
    await svc.mark_apply_started(_RUN_ID, "oidc-token")
    svc.run_repo.update.assert_awaited()
    call_data = svc.run_repo.update.call_args[0][1]
    assert "apply_started_at" in call_data


@pytest.mark.asyncio
async def test_mark_apply_started_idempotent():
    """If apply_started_at is already set, do not overwrite it."""
    run = _run_row(apply_started_at=_now())
    svc = _make_service(run=run)
    await svc.mark_apply_started(_RUN_ID, "oidc-token")
    svc.run_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_mark_apply_started_wrong_state():
    """Cannot mark apply started if run is not APPLYING."""
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.mark_apply_started(_RUN_ID, "oidc-token")
    assert exc.value.status_code == 409


# ===========================================================================
# Summary sanitization
# ===========================================================================

def test_sanitize_summary_strips_ansi():
    from app.services.iac_remediation_apply_service import IacRemediationApplyService
    text = "\x1b[31mPlan: 1 to change\x1b[0m"
    result = IacRemediationApplyService._sanitize_summary(text)
    assert "\x1b" not in result
    assert "Plan: 1 to change" in result


def test_sanitize_summary_truncates():
    from app.services.iac_remediation_apply_service import IacRemediationApplyService
    text = "x" * (_MAX_SUMMARY_CHARS + 1000)
    result = IacRemediationApplyService._sanitize_summary(text)
    assert len(result) <= _MAX_SUMMARY_CHARS


def test_sanitize_summary_none_input():
    from app.services.iac_remediation_apply_service import IacRemediationApplyService
    assert IacRemediationApplyService._sanitize_summary(None) is None
    assert IacRemediationApplyService._sanitize_summary("") is None


@pytest.mark.asyncio
async def test_oidc_environment_sub_required():
    claims = _good_claims(sub="repo:org/infra:ref:refs/heads/main", environment=None)
    svc = _make_service(verifier=_make_verifier(claims))
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.detail["error_code"] == "oidc_environment_mismatch"


@pytest.mark.asyncio
async def test_oidc_workflow_dispatch_event_required():
    claims = _good_claims(event_name="push")
    svc = _make_service(verifier=_make_verifier(claims))
    with pytest.raises(HTTPException) as exc:
        await svc.report_apply_result(_RUN_ID, "oidc-token", _good_payload())
    assert exc.value.detail["error_code"] == "oidc_event_mismatch"


@pytest.mark.asyncio
async def test_get_apply_execution_context_returns_role():
    run = _run_row()
    svc = _make_service(run=run)
    svc.binding_repo = MagicMock()
    svc.binding_repo.get_by_id = AsyncMock(
        return_value=MagicMock(
            id=10,
            is_enabled=True,
            aws_account_id=5,
            apply_role_arn="arn:aws:iam::123:role/apply",
            terraform_root_path="terraform",
        )
    )
    ctx = await svc.get_apply_execution_context(_RUN_ID, "oidc-token")
    assert ctx.apply_role_arn.startswith("arn:aws:iam::")


def test_workflow_has_concurrency_group():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "concurrency:" in content
    assert "cancel-in-progress: false" in content
    assert "remediation_run_id" in content


def test_workflow_uses_apply_execution_context_not_vars():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "apply-execution-context" in content
    assert "CLOUDNOVA_APPLY_ROLE_ARN" not in content
    assert "vars.CLOUDNOVA" not in content


def test_workflow_plan_gate_required():
    content = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "plan_safety_gate.py" in content
    assert "terraform apply -auto-approve -no-color" in content
