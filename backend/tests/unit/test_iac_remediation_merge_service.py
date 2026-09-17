"""Phase 3D-1 — IaC remediation merge detection tests."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.github.errors import GitHubError
from app.models.enums import AuditAction, IacRemediationRunStatus
from app.services.iac_remediation_merge_service import IacRemediationMergeService

_USER = 7
_ACCOUNT = 5
_RUN_ID = 1
_PR_NUMBER = 42
_PLANNED_SHA = "abc123def456"
_MERGE_SHA = "mergesha12345"
_BRANCH = "cloudnova/remediate/100-ebs_gp2_to_gp3"


def _now():
    return datetime.now(timezone.utc)


def _run_row(**kwargs):
    defaults = dict(
        id=_RUN_ID,
        approval_request_id=100,
        aws_account_id=_ACCOUNT,
        terraform_binding_id=10,
        status=IacRemediationRunStatus.PLAN_PASSED,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-abc",
        resource_type="ebs:volume",
        terraform_address="aws_ebs_volume.example",
        terraform_resource_type="aws_ebs_volume",
        default_branch="main",
        repository_identifier="org/infra",
        remediation_branch=_BRANCH,
        pull_request_number=_PR_NUMBER,
        pull_request_url="https://github.com/org/infra/pull/42",
        commit_sha=_PLANNED_SHA,
        planned_commit_sha=_PLANNED_SHA,
        plan_summary='{"status":"safe","safe":true}',
        plan_started_at=_now(),
        plan_completed_at=_now(),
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
    b = MagicMock(
        id=10,
        is_enabled=True,
        github_installation_id=42,
        repository_identifier="org/infra",
        default_branch="main",
        terraform_root_path="terraform",
        apply_role_arn="arn:aws:iam::123456789012:role/CloudNovaApply",
        aws_account_id=_ACCOUNT,
    )
    for k, v in kwargs.items():
        setattr(b, k, v)
    return b


def _pr_payload(**kwargs):
    defaults = dict(
        state="closed",
        merged=True,
        merge_commit_sha=_MERGE_SHA,
        head_sha=_PLANNED_SHA,
        base_ref="main",
        html_url="https://github.com/org/infra/pull/42",
        number=_PR_NUMBER,
    )
    defaults.update(kwargs)
    return defaults


def _make_service(*, run=None, binding=None, github_client=None):
    svc = IacRemediationMergeService.__new__(IacRemediationMergeService)
    svc.session = MagicMock()
    svc._github_client_override = github_client

    svc.accounts_repo = MagicMock()
    svc.run_repo = MagicMock()
    svc.binding_repo = MagicMock()
    svc.audit_service = MagicMock()

    run = run or _run_row()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(is_active=True))
    svc.run_repo.get_by_id = AsyncMock(return_value=run)

    async def _locked(_id):
        return run

    async def _update(_id, data):
        for key, value in data.items():
            setattr(run, key, value)
        return run

    svc.run_repo.get_by_id_locked = AsyncMock(side_effect=_locked)
    svc.run_repo.update = AsyncMock(side_effect=_update)
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding or _binding())
    svc.audit_service.log = AsyncMock()
    return svc


def _mock_gh(pr=None):
    gh = MagicMock()
    gh.get_pull_request = AsyncMock(return_value=pr or _pr_payload())
    gh.get_branch_sha = AsyncMock(return_value=_MERGE_SHA)
    gh.close = AsyncMock()
    return gh


@pytest.fixture(autouse=True)
def _patch_apply_dispatch():
    with patch(
        "app.services.iac_remediation_merge_service.IacRemediationApplyDispatchService.dispatch_if_needed",
        new_callable=AsyncMock,
    ):
        yield


# ===========================================================================
# start_awaiting_merge
# ===========================================================================

@pytest.mark.asyncio
async def test_plan_passed_to_awaiting_merge():
    svc = _make_service()
    result = await svc.start_awaiting_merge(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.AWAITING_MERGE
    svc.run_repo.update.assert_awaited()
    update_data = svc.run_repo.update.call_args.args[1]
    assert update_data["status"] == IacRemediationRunStatus.AWAITING_MERGE
    assert update_data.get("awaiting_merge_at") is not None


@pytest.mark.asyncio
async def test_await_merge_idempotent_already_awaiting():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run)
    result = await svc.start_awaiting_merge(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.AWAITING_MERGE
    svc.run_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_await_merge_idempotent_already_applying():
    run = _run_row(status=IacRemediationRunStatus.APPLYING)
    svc = _make_service(run=run)
    result = await svc.start_awaiting_merge(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.APPLYING
    svc.run_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_await_merge_invalid_state():
    run = _run_row(status=IacRemediationRunStatus.PR_CREATED)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.start_awaiting_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "invalid_remediation_state"


@pytest.mark.asyncio
async def test_await_merge_missing_pr_metadata():
    run = _run_row(pull_request_number=None)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.start_awaiting_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "invalid_remediation_state"


@pytest.mark.asyncio
async def test_await_merge_cross_account_isolation():
    svc = _make_service()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await svc.start_awaiting_merge(_USER, _RUN_ID)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_await_merge_audit_no_secrets():
    svc = _make_service()
    await svc.start_awaiting_merge(_USER, _RUN_ID)
    for call in svc.audit_service.log.call_args_list:
        details_str = str(call.kwargs.get("details", {})).lower()
        for keyword in ("token", "private_key", "secret", "password"):
            assert keyword not in details_str


# ===========================================================================
# check_merge
# ===========================================================================

@pytest.mark.asyncio
async def test_check_merge_pr_merged_transitions_to_applying():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    result = await svc.check_merge(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.APPLYING
    assert result.merged_commit_sha == _MERGE_SHA


@pytest.mark.asyncio
async def test_check_merge_pr_not_yet_merged():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    pr = _pr_payload(state="open", merged=False, merge_commit_sha=None)
    svc = _make_service(run=run, github_client=_mock_gh(pr=pr))
    result = await svc.check_merge(_USER, _RUN_ID)
    # Should return the run without transitioning
    assert result.status == IacRemediationRunStatus.AWAITING_MERGE
    updates = [c.args[1].get("status") for c in svc.run_repo.update.call_args_list]
    assert IacRemediationRunStatus.APPLYING not in updates


@pytest.mark.asyncio
async def test_check_merge_pr_closed_without_merge():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    pr = _pr_payload(state="closed", merged=False, merge_commit_sha=None)
    svc = _make_service(run=run, github_client=_mock_gh(pr=pr))
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "pr_closed_without_merge"


@pytest.mark.asyncio
async def test_check_merge_head_changed_after_plan():
    run = _run_row(
        status=IacRemediationRunStatus.AWAITING_MERGE,
        awaiting_merge_at=_now(),
        planned_commit_sha="original_sha",
    )
    pr = _pr_payload(merged=True, head_sha="DIFFERENT_SHA")
    svc = _make_service(run=run, github_client=_mock_gh(pr=pr))
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "pr_head_changed_after_plan"


@pytest.mark.asyncio
async def test_check_merge_no_merge_commit_sha():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    pr = _pr_payload(merged=True, merge_commit_sha=None)
    svc = _make_service(run=run, github_client=_mock_gh(pr=pr))
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_invalid_response"


@pytest.mark.asyncio
async def test_check_merge_wrong_repository():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, repository_identifier="other/repo")
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_repository_mismatch"


@pytest.mark.asyncio
async def test_check_merge_missing_pr_number():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, pull_request_number=None)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "invalid_remediation_state"


@pytest.mark.asyncio
async def test_check_merge_invalid_state_generating():
    run = _run_row(status=IacRemediationRunStatus.GENERATING)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "invalid_remediation_state"


@pytest.mark.asyncio
async def test_check_merge_cross_account_isolation():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE)
    svc = _make_service(run=run)
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_check_merge_github_auth_failure():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    gh = _mock_gh()
    gh.get_pull_request = AsyncMock(
        side_effect=GitHubError("Auth failed", code="github_authentication_failed", status_code=401)
    )
    svc = _make_service(run=run, github_client=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_authentication_failed"


@pytest.mark.asyncio
async def test_check_merge_github_permission_denied():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    gh = _mock_gh()
    gh.get_pull_request = AsyncMock(
        side_effect=GitHubError("Forbidden", code="github_repository_access_denied", status_code=403)
    )
    svc = _make_service(run=run, github_client=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_repository_access_denied"


@pytest.mark.asyncio
async def test_check_merge_github_pr_not_found():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    gh = _mock_gh()
    gh.get_pull_request = AsyncMock(
        side_effect=GitHubError("Not found", code="github_pr_not_found", status_code=404)
    )
    svc = _make_service(run=run, github_client=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.check_merge(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_pr_not_found"


@pytest.mark.asyncio
async def test_check_merge_idempotent_already_applying():
    run = _run_row(status=IacRemediationRunStatus.APPLYING, merged_commit_sha=_MERGE_SHA)
    svc = _make_service(run=run)
    result = await svc.check_merge(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.APPLYING
    # No GitHub call needed
    assert svc.binding_repo.get_by_id.await_count == 0


@pytest.mark.asyncio
async def test_check_merge_plan_passed_auto_advances_if_merged():
    """PR merged before await-merge was called — check_merge must handle PLAN_PASSED."""
    run = _run_row(status=IacRemediationRunStatus.PLAN_PASSED)
    svc = _make_service(run=run, github_client=_mock_gh())
    result = await svc.check_merge(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.APPLYING


@pytest.mark.asyncio
async def test_check_merge_no_auto_merge():
    """CloudNova must not instruct GitHub to merge."""
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    gh = _mock_gh(pr=_pr_payload(state="open", merged=False, merge_commit_sha=None))
    svc = _make_service(run=run, github_client=gh)
    await svc.check_merge(_USER, _RUN_ID)
    # No merge call should have been made; create_pull_request is a write op,
    # but it should never be called during a merge-check.
    gh.get_pull_request.assert_awaited_once()  # only read call was made


@pytest.mark.asyncio
async def test_check_merge_audit_no_secrets():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    await svc.check_merge(_USER, _RUN_ID)
    for call in svc.audit_service.log.call_args_list:
        details_str = str(call.kwargs.get("details", {})).lower()
        for keyword in ("token", "private_key", "secret", "password", "aws_"):
            assert keyword not in details_str, f"'{keyword}' found in audit: {call.kwargs}"


@pytest.mark.asyncio
async def test_check_merge_no_credentials_persisted():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    await svc.check_merge(_USER, _RUN_ID)
    for call in svc.run_repo.update.call_args_list:
        data = call.args[1]
        for key in data:
            assert "token" not in key.lower()
            assert "private_key" not in key.lower()
            assert "secret" not in key.lower()
            assert "credential" not in key.lower()


@pytest.mark.asyncio
async def test_check_merge_no_terraform_state_persisted():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    await svc.check_merge(_USER, _RUN_ID)
    for call in svc.run_repo.update.call_args_list:
        data_str = str(call.args[1]).lower()
        assert "tfstate" not in data_str
        assert "terraform_state" not in data_str


@pytest.mark.asyncio
async def test_check_merge_safe_response_no_tokens():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    result = await svc.check_merge(_USER, _RUN_ID)
    result_str = str(result.model_dump()).lower()
    for keyword in ("token", "private_key", "secret", "password"):
        assert keyword not in result_str, f"Found '{keyword}' in response"


@pytest.mark.asyncio
async def test_check_merge_concurrent_protection():
    """Simulate concurrent check: second call sees APPLYING state."""
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    result1 = await svc.check_merge(_USER, _RUN_ID)
    assert result1.status == IacRemediationRunStatus.APPLYING

    # Simulate second call with run already in APPLYING
    run2 = _run_row(status=IacRemediationRunStatus.APPLYING, merged_commit_sha=_MERGE_SHA)
    svc2 = _make_service(run=run2)
    result2 = await svc2.check_merge(_USER, _RUN_ID)
    assert result2.status == IacRemediationRunStatus.APPLYING
    svc2.binding_repo.get_by_id.assert_not_awaited()


@pytest.mark.asyncio
async def test_await_merge_audit_actions_recorded():
    svc = _make_service()
    await svc.start_awaiting_merge(_USER, _RUN_ID)
    logged_actions = [call.kwargs["action"] for call in svc.audit_service.log.call_args_list]
    assert AuditAction.IAC_REMEDIATION_AWAITING_MERGE in logged_actions
    assert AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED in logged_actions


@pytest.mark.asyncio
async def test_check_merge_audit_actions_recorded():
    run = _run_row(status=IacRemediationRunStatus.AWAITING_MERGE, awaiting_merge_at=_now())
    svc = _make_service(run=run, github_client=_mock_gh())
    await svc.check_merge(_USER, _RUN_ID)
    logged_actions = [call.kwargs["action"] for call in svc.audit_service.log.call_args_list]
    assert AuditAction.IAC_REMEDIATION_MERGE_DETECTED in logged_actions
    assert AuditAction.IAC_REMEDIATION_APPLYING_ENTERED in logged_actions
    assert AuditAction.IAC_REMEDIATION_RUN_STATUS_CHANGED in logged_actions
