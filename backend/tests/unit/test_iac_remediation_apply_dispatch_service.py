"""Phase 3D-2B — apply workflow dispatch tests."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.enums import IacRemediationRunStatus
from app.services.iac_remediation_apply_dispatch_service import IacRemediationApplyDispatchService

_RUN_ID = 1
_ACCOUNT = 5
_MERGE_SHA = "aabbcc1122334455667788990011223344556677"
_BRANCH = "main"


def _run_row(**kwargs):
    defaults = dict(
        id=_RUN_ID,
        aws_account_id=_ACCOUNT,
        terraform_binding_id=10,
        status=IacRemediationRunStatus.APPLYING,
        rule_id="ebs_gp2_to_gp3",
        merged_commit_sha=_MERGE_SHA,
        default_branch=_BRANCH,
        terraform_address="aws_ebs_volume.example",
        repository_identifier="org/infra",
        apply_workflow_dispatched_at=None,
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _binding(**kwargs):
    b = MagicMock(
        id=10,
        aws_account_id=_ACCOUNT,
        is_enabled=True,
        github_installation_id=42,
        repository_identifier="org/infra",
        default_branch=_BRANCH,
        terraform_root_path="terraform",
        apply_role_arn="arn:aws:iam::123456789012:role/CloudNovaApply",
    )
    for k, v in kwargs.items():
        setattr(b, k, v)
    return b


def _make_svc(*, run=None, binding=None, gh=None):
    svc = IacRemediationApplyDispatchService.__new__(IacRemediationApplyDispatchService)
    svc.session = MagicMock()
    svc._github_client_override = gh
    svc.run_repo = MagicMock()
    svc.binding_repo = MagicMock()
    svc.accounts_repo = MagicMock()
    svc.audit_service = MagicMock()
    svc.run_repo.get_by_id = AsyncMock(return_value=run or _run_row())
    svc.binding_repo.get_by_id = AsyncMock(return_value=binding or _binding())
    svc.accounts_repo.get_by_id = AsyncMock(return_value=MagicMock(default_region="us-east-1"))
    svc.run_repo.update = AsyncMock()
    svc.audit_service.log = AsyncMock()
    return svc


def _gh(*, branch_sha=_MERGE_SHA):
    gh = MagicMock()
    gh.get_branch_sha = AsyncMock(return_value=branch_sha)
    gh.dispatch_workflow = AsyncMock()
    gh.close = AsyncMock()
    return gh


@pytest.mark.asyncio
@patch("app.services.iac_remediation_apply_dispatch_service.get_settings")
async def test_dispatch_uses_default_branch_ref(mock_settings):
    mock_settings.return_value = MagicMock(CLOUDNOVA_PUBLIC_API_URL="https://api.example.com")
    gh = _gh()
    svc = _make_svc(gh=gh)
    await svc.dispatch_if_needed(_RUN_ID, user_id=7)
    gh.dispatch_workflow.assert_awaited_once()
    assert gh.dispatch_workflow.await_args.kwargs["ref"] == _BRANCH


@pytest.mark.asyncio
@patch("app.services.iac_remediation_apply_dispatch_service.get_settings")
async def test_dispatch_requires_branch_head_matches_merge(mock_settings):
    mock_settings.return_value = MagicMock(CLOUDNOVA_PUBLIC_API_URL="https://api.example.com")
    gh = _gh(branch_sha="0000000000000000000000000000000000000000")
    svc = _make_svc(gh=gh)
    with pytest.raises(HTTPException) as exc:
        await svc.dispatch_if_needed(_RUN_ID, user_id=7)
    assert exc.value.detail["error_code"] == "default_branch_head_mismatch"
    gh.dispatch_workflow.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_idempotent_when_already_dispatched():
    run = _run_row(apply_workflow_dispatched_at=datetime.now(timezone.utc))
    gh = _gh()
    svc = _make_svc(run=run, gh=gh)
    await svc.dispatch_if_needed(_RUN_ID, user_id=7)
    gh.dispatch_workflow.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_rejects_missing_apply_role():
    svc = _make_svc(binding=_binding(apply_role_arn=None))
    with pytest.raises(HTTPException) as exc:
        await svc.dispatch_if_needed(_RUN_ID, user_id=7)
    assert exc.value.detail["error_code"] == "missing_apply_role_arn"


@pytest.mark.asyncio
async def test_dispatch_rejects_unsupported_rule():
    svc = _make_svc(run=_run_row(rule_id="ec2_idle_underutilized"))
    with pytest.raises(HTTPException) as exc:
        await svc.dispatch_if_needed(_RUN_ID, user_id=7)
    assert exc.value.detail["error_code"] == "unsupported_apply_rule"
