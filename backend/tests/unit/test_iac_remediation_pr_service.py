"""
IacRemediationPrService unit tests — Phase 3B-2.

All GitHub API calls are mocked; no real network requests are made.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.github.errors import GitHubError
from app.models.enums import IacRemediationRunStatus
from app.schemas.iac_remediation import IacRemediationRunResponse
from app.schemas.terraform import TerraformChangeResult
from app.services.iac_remediation_pr_service import IacRemediationPrService, _build_pr_body

# ──────────────────────────────────────────────────────────────────────────────
# Fixtures / helpers
# ──────────────────────────────────────────────────────────────────────────────

_USER = 7
_ACCOUNT = 5
_APPROVAL_ID = 100
_RUN_ID = 1
_BINDING_ID = 10


def _now():
    return datetime.now(timezone.utc)


def _run_row(**kwargs):
    defaults = dict(
        id=_RUN_ID,
        approval_request_id=_APPROVAL_ID,
        aws_account_id=_ACCOUNT,
        terraform_binding_id=_BINDING_ID,
        initiated_by_user_id=_USER,
        status=IacRemediationRunStatus.GENERATING,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-abc123",
        resource_type="ebs:volume",
        terraform_address="aws_ebs_volume.my_vol",
        terraform_resource_type="aws_ebs_volume",
        repository_identifier="org/infra",
        default_branch="main",
        remediation_branch=None,
        pull_request_number=None,
        pull_request_url=None,
        commit_sha=None,
        planned_commit_sha=None,
        plan_summary=None,
        plan_started_at=None,
        plan_completed_at=None,
        awaiting_merge_at=None,
        merged_commit_sha=None,
        applying_at=None,
        error_code=None,
        error_message=None,
        apply_started_at=None,
        apply_completed_at=None,
        applied_commit_sha=None,
        apply_summary=None,
        created_at=_now(),
        updated_at=_now(),
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _binding(**kwargs):
    defaults = dict(
        id=_BINDING_ID,
        aws_account_id=_ACCOUNT,
        is_enabled=True,
        github_installation_id=42,
        repository_identifier="org/infra",
        default_branch="main",
        terraform_root_path="terraform/prod",
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _change_result(**kwargs):
    defaults = dict(
        success=True,
        change_type="attribute_update",
        rule_id="ebs_gp2_to_gp3",
        aws_resource_id="vol-abc123",
        resource_type="ebs:volume",
        generated_at=_now(),
        changed_attributes=["type"],
        original_value="gp2",
        proposed_value="gp3",
        unified_diff="--- a/volume.tf\n+++ b/volume.tf\n-  type = \"gp2\"\n+  type = \"gp3\"",
        terraform_address="aws_ebs_volume.my_vol",
        terraform_resource_type="aws_ebs_volume",
        binding_id=_BINDING_ID,
        repository_identifier="org/infra",
        source_file_path="volume.tf",
        patched_file_relative_path="volume.tf",
        patched_file_content='resource "aws_ebs_volume" "my_vol" {\n  type = "gp3"\n}\n',
        reason=None,
    )
    defaults.update(kwargs)
    return TerraformChangeResult(**defaults)


def _make_service(run=None, binding=None, change=None, github_client=None):
    """Build a fully mocked IacRemediationPrService."""
    svc = IacRemediationPrService.__new__(IacRemediationPrService)
    svc.session = MagicMock()
    svc._github_client_override = github_client

    svc.accounts_repo = MagicMock()
    svc.run_repo = MagicMock()
    svc.binding_repo = MagicMock()
    svc.audit_service = MagicMock()
    svc.change_service = MagicMock()

    # Default async returns
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(is_active=True))
    svc.run_repo.get_by_id = AsyncMock(return_value=run or _run_row())
    svc.run_repo.get_by_id_locked = AsyncMock(return_value=run or _run_row())
    svc.run_repo.update = AsyncMock(
        return_value=_run_row(
            status=IacRemediationRunStatus.PR_CREATED,
            remediation_branch=f"cloudnova/remediate/{_APPROVAL_ID}-ebs_gp2_to_gp3",
            commit_sha="abc123sha",
            pull_request_number=42,
            pull_request_url="https://github.com/org/infra/pull/42",
        )
    )
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding or _binding())
    svc.audit_service.log = AsyncMock()
    svc.change_service.generate_change = AsyncMock(return_value=change or _change_result())

    return svc


def _mock_github_client(
    *,
    base_sha="deadbeef1234",
    file_sha="aabbcc",
    commit_sha="abc123sha",
    pr_number=42,
    pr_url="https://github.com/org/infra/pull/42",
):
    """Return a mocked GitHubClient with all write methods stubbed."""
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=base_sha)
    gh.create_branch = AsyncMock(return_value=None)
    gh.get_file_sha = AsyncMock(return_value=file_sha)
    gh.create_or_update_file = AsyncMock(return_value=commit_sha)
    gh.create_pull_request = AsyncMock(return_value=(pr_number, pr_url))
    gh.close = AsyncMock()
    return gh


# ──────────────────────────────────────────────────────────────────────────────
# 1. Successful path
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_pr_success():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)

    result = await svc.create_pr(_USER, _RUN_ID)

    assert result.status == IacRemediationRunStatus.PR_CREATED
    assert result.pull_request_number == 42
    assert result.pull_request_url == "https://github.com/org/infra/pull/42"
    assert result.commit_sha == "abc123sha"
    assert result.remediation_branch == f"cloudnova/remediate/{_APPROVAL_ID}-ebs_gp2_to_gp3"


# ──────────────────────────────────────────────────────────────────────────────
# 2. Correct branch naming
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_correct_branch_name():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)

    await svc.create_pr(_USER, _RUN_ID)

    gh.create_branch.assert_awaited_once()
    _, branch_arg, _, _ = gh.create_branch.call_args.args
    assert branch_arg == f"cloudnova/remediate/{_APPROVAL_ID}-ebs_gp2_to_gp3"


# ──────────────────────────────────────────────────────────────────────────────
# 3. Correct base branch used for PR and branch creation
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_correct_base_branch():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh, binding=_binding(default_branch="develop"))

    await svc.create_pr(_USER, _RUN_ID)

    gh.get_branch_sha.assert_awaited_once_with("org/infra", "develop", 42)
    # args: repo_id, title, body, head_branch, base_branch, installation_id
    _, _, _, head_b, base_b, _ = gh.create_pull_request.call_args.args
    assert base_b == "develop"


# ──────────────────────────────────────────────────────────────────────────────
# 4. Correct repository used
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_correct_repository():
    gh = _mock_github_client()
    binding = _binding(repository_identifier="myorg/myrepo")
    run = _run_row(repository_identifier="myorg/myrepo")
    svc = _make_service(github_client=gh, binding=binding, run=run)

    await svc.create_pr(_USER, _RUN_ID)

    gh.get_branch_sha.assert_awaited_once_with("myorg/myrepo", "main", 42)
    repo_arg, *_ = gh.create_or_update_file.call_args.args
    assert repo_arg == "myorg/myrepo"


# ──────────────────────────────────────────────────────────────────────────────
# 5. Correct changed file — only one file committed
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_only_one_file_committed():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)

    await svc.create_pr(_USER, _RUN_ID)

    # create_or_update_file called exactly once
    assert gh.create_or_update_file.await_count == 1


# ──────────────────────────────────────────────────────────────────────────────
# 6. File path is built from terraform_root_path + source_file_path
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_correct_file_path_with_root():
    gh = _mock_github_client()
    binding = _binding(terraform_root_path="terraform/prod")
    change = _change_result(patched_file_relative_path="volume.tf")
    svc = _make_service(github_client=gh, binding=binding, change=change)

    await svc.create_pr(_USER, _RUN_ID)

    _, file_path_arg, *_ = gh.create_or_update_file.call_args.args
    assert file_path_arg == "terraform/prod/volume.tf"


@pytest.mark.asyncio
async def test_correct_file_path_no_root():
    gh = _mock_github_client()
    binding = _binding(terraform_root_path="")
    change = _change_result(patched_file_relative_path="main.tf")
    svc = _make_service(github_client=gh, binding=binding, change=change)

    await svc.create_pr(_USER, _RUN_ID)

    _, file_path_arg, *_ = gh.create_or_update_file.call_args.args
    assert file_path_arg == "main.tf"


# ──────────────────────────────────────────────────────────────────────────────
# 7. Idempotency — run already has a PR number
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_idempotent_if_pr_already_exists():
    already_done_run = _run_row(
        status=IacRemediationRunStatus.PR_CREATED,
        pull_request_number=99,
        pull_request_url="https://github.com/org/infra/pull/99",
        commit_sha="existing",
        remediation_branch="cloudnova/remediate/100-ebs_gp2_to_gp3",
    )
    gh = _mock_github_client()
    svc = _make_service(run=already_done_run, github_client=gh)

    result = await svc.create_pr(_USER, _RUN_ID)

    assert result.pull_request_number == 99
    # No GitHub writes should have been made
    gh.create_branch.assert_not_awaited()
    gh.create_or_update_file.assert_not_awaited()
    gh.create_pull_request.assert_not_awaited()


# ──────────────────────────────────────────────────────────────────────────────
# 8. Existing branch is handled — create_branch 422 silently ignored
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_existing_branch_handled_gracefully():
    gh = _mock_github_client()
    gh.create_branch = AsyncMock(return_value=None)  # 422 already handled inside client
    svc = _make_service(github_client=gh)

    result = await svc.create_pr(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.PR_CREATED


# ──────────────────────────────────────────────────────────────────────────────
# 9. Invalid state — not GENERATING
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_invalid_state_not_generating():
    run = _run_row(status=IacRemediationRunStatus.FAILED)
    gh = _mock_github_client()
    svc = _make_service(run=run, github_client=gh)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["error_code"] == "invalid_remediation_state"


# ──────────────────────────────────────────────────────────────────────────────
# 10. GitHub authentication failure
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_auth_failure():
    gh = _mock_github_client()
    gh.get_branch_sha = AsyncMock(
        side_effect=GitHubError("Auth failed", code="github_authentication_failed", status_code=401)
    )
    svc = _make_service(github_client=gh)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error_code"] == "github_authentication_failed"
    # Run should have been transitioned to FAILED
    svc.run_repo.update.assert_awaited()


# ──────────────────────────────────────────────────────────────────────────────
# 11. GitHub permission denied
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_permission_denied():
    gh = _mock_github_client()
    gh.create_branch = AsyncMock(
        side_effect=GitHubError("Permission denied", code="github_repository_access_denied", status_code=403)
    )
    svc = _make_service(github_client=gh)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error_code"] == "github_repository_access_denied"


# ──────────────────────────────────────────────────────────────────────────────
# 12. Repository not found
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_repository_not_found():
    gh = _mock_github_client()
    gh.get_branch_sha = AsyncMock(
        side_effect=GitHubError("Not found", code="github_repository_not_found", status_code=404)
    )
    svc = _make_service(github_client=gh)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error_code"] == "github_repository_not_found"


# ──────────────────────────────────────────────────────────────────────────────
# 13. Commit conflict
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_commit_conflict():
    gh = _mock_github_client()
    gh.create_or_update_file = AsyncMock(
        side_effect=GitHubError("Conflict", code="github_conflict", status_code=409)
    )
    svc = _make_service(github_client=gh)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error_code"] == "github_conflict"


# ──────────────────────────────────────────────────────────────────────────────
# 14. PR creation failure
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pr_creation_failure():
    gh = _mock_github_client()
    gh.create_pull_request = AsyncMock(
        side_effect=GitHubError("PR failed", code="github_pr_creation_failed", status_code=422)
    )
    svc = _make_service(github_client=gh)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error_code"] == "github_pr_creation_failed"


# ──────────────────────────────────────────────────────────────────────────────
# 15. Terraform change generation failed
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_change_generation_failed():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh, change=_change_result(success=False, reason="already_gp3"))
    # Override generate_change to return a failed result
    svc.change_service.generate_change = AsyncMock(
        return_value=_change_result(success=False, reason="already_gp3")
    )

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["error_code"] == "terraform_change_generation_failed"


# ──────────────────────────────────────────────────────────────────────────────
# 16. Cross-account isolation — user cannot access a different user's run
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cross_account_isolation():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)
    # Simulate account not belonging to user
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 403
    gh.create_branch.assert_not_awaited()


# ──────────────────────────────────────────────────────────────────────────────
# 17. Run not found
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_not_found():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)
    svc.run_repo.get_by_id = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 404


# ──────────────────────────────────────────────────────────────────────────────
# 18. Binding disabled → fail before any GitHub call
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_disabled_binding_fails_before_github():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh, binding=_binding(is_enabled=False))

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["error_code"] == "terraform_binding_unavailable"
    gh.create_branch.assert_not_awaited()


# ──────────────────────────────────────────────────────────────────────────────
# 19. Missing GitHub installation → fail before any GitHub call
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_missing_github_installation():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh, binding=_binding(github_installation_id=None))

    with pytest.raises(HTTPException) as exc_info:
        await svc.create_pr(_USER, _RUN_ID)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["error_code"] == "github_authentication_failed"


# ──────────────────────────────────────────────────────────────────────────────
# 20. Secrets never appear in API response or persisted data
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_secrets_not_in_response():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)

    result = await svc.create_pr(_USER, _RUN_ID)

    result_dict = result.model_dump()
    result_str = str(result_dict).lower()
    for secret_keyword in ("token", "private_key", "pem", "secret", "password", "credential"):
        assert secret_keyword not in result_str, (
            f"Secret keyword '{secret_keyword}' found in response"
        )


@pytest.mark.asyncio
async def test_tokens_not_persisted():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)
    await svc.create_pr(_USER, _RUN_ID)

    # Check the update call does not contain any token/secret fields
    update_call_kwargs = svc.run_repo.update.call_args
    assert update_call_kwargs is not None
    updated_data: dict = update_call_kwargs.args[1]
    for key in updated_data:
        assert "token" not in key.lower()
        assert "private_key" not in key.lower()
        assert "secret" not in key.lower()


# ──────────────────────────────────────────────────────────────────────────────
# 21. PR body contains safe metadata only
# ──────────────────────────────────────────────────────────────────────────────

def test_pr_body_safe_content():
    run = _run_row()
    body = _build_pr_body(run, "--- diff ---")
    assert "vol-abc123" in body
    assert "ebs_gp2_to_gp3" in body
    assert str(_APPROVAL_ID) in body
    assert "aws_ebs_volume.my_vol" in body
    # Ensure no secret patterns
    for keyword in ("token", "private_key", "pem", "secret", "password"):
        assert keyword not in body.lower()


def test_pr_body_no_diff_when_none():
    run = _run_row()
    body = _build_pr_body(run, None)
    assert "```diff" not in body
    assert "CloudNova" in body


# ──────────────────────────────────────────────────────────────────────────────
# 22. State transitioned to FAILED on GitHub error; error_code persisted
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_failed_state_on_github_error():
    gh = _mock_github_client()
    gh.create_branch = AsyncMock(
        side_effect=GitHubError("Branch failed", code="github_branch_creation_failed", status_code=500)
    )
    svc = _make_service(github_client=gh)

    with pytest.raises(HTTPException):
        await svc.create_pr(_USER, _RUN_ID)

    svc.run_repo.update.assert_awaited()
    update_data = svc.run_repo.update.call_args.args[1]
    assert update_data["status"] == IacRemediationRunStatus.FAILED
    assert update_data["error_code"] == "github_branch_creation_failed"


# ──────────────────────────────────────────────────────────────────────────────
# 23. Audit events recorded for branch, commit, PR
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_audit_events_recorded():
    from app.models.enums import AuditAction

    gh = _mock_github_client()
    svc = _make_service(github_client=gh)

    await svc.create_pr(_USER, _RUN_ID)

    logged_actions = [call.kwargs["action"] for call in svc.audit_service.log.call_args_list]
    assert AuditAction.IAC_REMEDIATION_BRANCH_CREATED in logged_actions
    assert AuditAction.IAC_REMEDIATION_COMMIT_CREATED in logged_actions
    assert AuditAction.IAC_REMEDIATION_PR_CREATED in logged_actions
    assert AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED in logged_actions


# ──────────────────────────────────────────────────────────────────────────────
# 24. Audit events do not contain raw tokens or private keys
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_audit_events_no_secrets():
    gh = _mock_github_client()
    svc = _make_service(github_client=gh)
    await svc.create_pr(_USER, _RUN_ID)

    for call in svc.audit_service.log.call_args_list:
        details = call.kwargs.get("details", {})
        details_str = str(details).lower()
        for keyword in ("token", "private_key", "pem", "secret", "password"):
            assert keyword not in details_str, (
                f"Secret keyword '{keyword}' found in audit details: {details}"
            )
