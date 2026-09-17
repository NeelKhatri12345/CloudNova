"""Phase 3C — IaC remediation Terraform plan service tests."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.github.errors import GitHubError
from app.models.enums import IacRemediationRunStatus
from app.services.iac_remediation_plan_service import IacRemediationPlanService
from app.services.terraform.source_provider import TerraformSourceFile
from app.services.terraform.terraform_cli import TerraformCliRunner, TerraformCommandResult

_USER = 7
_ACCOUNT = 5
_RUN_ID = 1
_COMMIT = "abc123def456"
_BRANCH = "cloudnova/remediate/100-ebs_gp2_to_gp3"


def _now():
    return datetime.now(timezone.utc)


def _run_row(**kwargs):
    defaults = dict(
        id=_RUN_ID,
        approval_request_id=100,
        aws_account_id=_ACCOUNT,
        terraform_binding_id=10,
        status=IacRemediationRunStatus.PR_CREATED,
        rule_id="ebs_gp2_to_gp3",
        resource_id="vol-abc",
        resource_type="ebs:volume",
        terraform_address="aws_ebs_volume.example",
        terraform_resource_type="aws_ebs_volume",
        default_branch="main",
        pull_request_url="https://github.com/org/infra/pull/7",
        repository_identifier="org/infra",
        remediation_branch=_BRANCH,
        commit_sha=_COMMIT,
        pull_request_number=7,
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
    b = MagicMock(
        id=10,
        is_enabled=True,
        github_installation_id=42,
        repository_identifier="org/infra",
        default_branch="main",
        terraform_root_path="terraform",
    )
    for k, v in kwargs.items():
        setattr(b, k, v)
    return b


def _mock_cli(plan_json: dict) -> TerraformCliRunner:
    runner = MagicMock(spec=TerraformCliRunner)
    runner.is_available.return_value = True
    runner.read_version.return_value = "1.5.0"
    runner.init.return_value = TerraformCommandResult(success=True, exit_code=0)
    runner.plan.return_value = TerraformCommandResult(success=True, exit_code=0)
    runner.show_json.return_value = TerraformCommandResult(
        success=True,
        exit_code=0,
        stdout_json=plan_json,
    )
    return runner


_SAFE_PLAN = {
    "resource_changes": [
        {
            "address": "aws_ebs_volume.example",
            "type": "aws_ebs_volume",
            "change": {
                "actions": ["update"],
                "before": {"type": "gp2"},
                "after": {"type": "gp3"},
                "after_unknown": {},
            },
        }
    ]
}


def _make_service(
    *,
    run=None,
    binding=None,
    github_client=None,
    source_provider=None,
    cli=None,
):
    svc = IacRemediationPlanService.__new__(IacRemediationPlanService)
    svc.session = MagicMock()
    svc._github_client_override = github_client
    svc._source_provider_override = source_provider
    svc._cli = cli or _mock_cli(_SAFE_PLAN)

    svc.accounts_repo = MagicMock()
    svc.run_repo = MagicMock()
    svc.binding_repo = MagicMock()
    svc.audit_service = MagicMock()

    run = run or _run_row()
    passed_run = _run_row(
        status=IacRemediationRunStatus.PLAN_PASSED,
        planned_commit_sha=_COMMIT,
        plan_summary=json.dumps({"safe": True, "status": "safe"}),
        plan_completed_at=_now(),
    )

    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=MagicMock(is_active=True, role_arn=None))
    svc.run_repo.get_by_id = AsyncMock(return_value=run)

    _lock_state = {"status": run.status}

    async def _locked(_run_id):
        return _run_row(status=_lock_state["status"])

    async def _update(_run_id, data):
        if "status" in data:
            _lock_state["status"] = data["status"]
        merged = dict(data)
        merged["status"] = _lock_state["status"]
        return _run_row(**merged)

    svc.run_repo.get_by_id_locked = AsyncMock(side_effect=_locked)
    svc.run_repo.update = AsyncMock(side_effect=_update)
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding or _binding())
    svc.audit_service.log = AsyncMock()
    return svc


@pytest.fixture
def immediate_blocking():
    async def _run(fn):
        return fn()

    with patch("app.services.iac_remediation_plan_service.run_blocking", side_effect=_run):
        yield


@pytest.fixture
def source_provider():
    provider = MagicMock()
    provider.load_terraform_root_files = AsyncMock(
        return_value=[
            TerraformSourceFile(
                relative_path="volume.tf",
                content='resource "aws_ebs_volume" "example" { type = "gp3" }',
            )
        ]
    )
    return provider


@pytest.mark.asyncio
async def test_pr_created_to_plan_passed(immediate_blocking, source_provider):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()

    svc = _make_service(github_client=gh, source_provider=source_provider)
    with patch(
        "app.services.terraform.plan_execution.build_terraform_aws_env",
        return_value={"PATH": "/usr/bin"},
    ):
        result = await svc.run_plan(_USER, _RUN_ID)

    assert result.status == IacRemediationRunStatus.PLAN_PASSED
    updates = [c.args[1] for c in svc.run_repo.update.call_args_list]
    assert any(u.get("status") == IacRemediationRunStatus.PLAN_RUNNING for u in updates)


@pytest.mark.asyncio
async def test_unsafe_plan_plan_failed(immediate_blocking, source_provider):
    unsafe_plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["delete"],
                    "before": {"type": "gp2"},
                    "after": None,
                    "after_unknown": {},
                },
            }
        ]
    }
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh, source_provider=source_provider, cli=_mock_cli(unsafe_plan))
    with patch(
        "app.services.terraform.plan_execution.build_terraform_aws_env",
        return_value={},
    ):
        result = await svc.run_plan(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.PLAN_FAILED
    assert result.error_code == "terraform_safety_validation_failed"


@pytest.mark.asyncio
async def test_init_failure(immediate_blocking, source_provider):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    cli = _mock_cli({})
    cli.init.return_value = TerraformCommandResult(
        success=False,
        exit_code=1,
        reason_code="terraform_init_failed",
        message="init failed",
    )
    svc = _make_service(github_client=gh, source_provider=source_provider, cli=cli)
    with patch("app.services.terraform.plan_execution.build_terraform_aws_env", return_value={}):
        result = await svc.run_plan(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.PLAN_FAILED
    assert result.error_code == "terraform_init_failed"


@pytest.mark.asyncio
async def test_plan_timeout(immediate_blocking, source_provider):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    cli = _mock_cli({})
    cli.plan.return_value = TerraformCommandResult(
        success=False,
        exit_code=-1,
        reason_code="terraform_timeout",
        message="timeout",
    )
    svc = _make_service(github_client=gh, source_provider=source_provider, cli=cli)
    with patch("app.services.terraform.plan_execution.build_terraform_aws_env", return_value={}):
        result = await svc.run_plan(_USER, _RUN_ID)
    assert result.error_code == "terraform_plan_timeout"


@pytest.mark.asyncio
async def test_invalid_plan_json(immediate_blocking, source_provider):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    cli = _mock_cli({})
    cli.show_json.return_value = TerraformCommandResult(success=True, exit_code=0, stdout_json=[])
    svc = _make_service(github_client=gh, source_provider=source_provider, cli=cli)
    with patch("app.services.terraform.plan_execution.build_terraform_aws_env", return_value={}):
        result = await svc.run_plan(_USER, _RUN_ID)
    assert result.error_code == "terraform_invalid_plan"


@pytest.mark.asyncio
async def test_branch_missing():
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(
        side_effect=GitHubError("missing", code="github_branch_not_found", status_code=404),
    )
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_branch_not_found"


@pytest.mark.asyncio
async def test_commit_missing():
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(
        side_effect=GitHubError("missing", code="github_commit_not_found", status_code=404),
    )
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_commit_not_found"


@pytest.mark.asyncio
async def test_branch_tip_changed():
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value="newertip000")
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_branch_changed"


@pytest.mark.asyncio
async def test_uses_commit_ref_not_default_branch(immediate_blocking, source_provider):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh, source_provider=source_provider)
    with patch(
        "app.services.terraform.plan_execution.build_terraform_aws_env",
        return_value={},
    ):
        await svc.run_plan(_USER, _RUN_ID)
    source_provider.load_terraform_root_files.assert_awaited_once()
    _, kwargs = source_provider.load_terraform_root_files.call_args
    assert kwargs.get("git_ref") == _COMMIT


@pytest.mark.asyncio
async def test_idempotent_plan_passed():
    run = _run_row(status=IacRemediationRunStatus.PLAN_PASSED, plan_summary='{"safe":true}')
    svc = _make_service(run=run)
    result = await svc.run_plan(_USER, _RUN_ID)
    assert result.status == IacRemediationRunStatus.PLAN_PASSED
    svc.run_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_concurrent_plan_running():
    run = _run_row(status=IacRemediationRunStatus.PLAN_RUNNING)
    svc = _make_service(run=run)
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "plan_already_running"


@pytest.mark.asyncio
async def test_invalid_state_generating():
    svc = _make_service(run=_run_row(status=IacRemediationRunStatus.GENERATING))
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "invalid_remediation_state"


@pytest.mark.asyncio
async def test_cross_account_isolation():
    svc = _make_service()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_repository_mismatch():
    svc = _make_service(run=_run_row(repository_identifier="other/repo"))
    with pytest.raises(HTTPException) as exc:
        await svc.run_plan(_USER, _RUN_ID)
    assert exc.value.detail["error_code"] == "github_repository_mismatch"


@pytest.mark.asyncio
async def test_no_full_plan_json_persisted(immediate_blocking, source_provider):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh, source_provider=source_provider)
    with patch(
        "app.services.terraform.plan_execution.build_terraform_aws_env",
        return_value={},
    ):
        await svc.run_plan(_USER, _RUN_ID)
    for call in svc.run_repo.update.call_args_list:
        summary = call.args[1].get("plan_summary")
        if summary:
            assert "resource_changes" not in summary
            assert "AWS_SECRET" not in summary


@pytest.mark.asyncio
async def test_audit_events_no_secrets(immediate_blocking, source_provider):
    from app.models.enums import AuditAction

    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=_COMMIT)
    gh.get_commit_sha = AsyncMock(return_value=_COMMIT)
    gh.close = AsyncMock()
    svc = _make_service(github_client=gh, source_provider=source_provider)
    with patch(
        "app.services.terraform.plan_execution.build_terraform_aws_env",
        return_value={},
    ):
        await svc.run_plan(_USER, _RUN_ID)
    for call in svc.audit_service.log.call_args_list:
        details = str(call.kwargs.get("details", {})).lower()
        for keyword in ("token", "private_key", "secret", "password"):
            assert keyword not in details
