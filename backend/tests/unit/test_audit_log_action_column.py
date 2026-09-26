"""Audit log action column must fit every AuditAction (schema regression)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.audit_log import AuditLog
from app.models.enums import AuditAction
from app.services.audit_service import AuditService


_AUDIT_ACTION_COLUMN_LENGTH = 64


def _max_audit_action_storage_length() -> int:
    """Longest string SQLAlchemy may persist for any AuditAction (value or name)."""
    return max(
        max(len(member.value) for member in AuditAction),
        max(len(member.name) for member in AuditAction),
    )


def test_audit_action_column_length_fits_all_actions():
    col = AuditLog.__table__.c.action
    assert col.type.length == _AUDIT_ACTION_COLUMN_LENGTH
    assert _max_audit_action_storage_length() <= col.type.length


def test_longest_historical_iac_action_value_length():
    """Legacy IaC audit actions may still exist in historical rows."""
    action = AuditAction.IAC_REMEDIATION_APPLY_DISPATCH_FAILED
    assert len(action.value) <= _AUDIT_ACTION_COLUMN_LENGTH
    assert len(action.name) <= _AUDIT_ACTION_COLUMN_LENGTH


@pytest.mark.asyncio
async def test_audit_service_persists_legacy_iac_action():
    session = MagicMock()
    repo = MagicMock()
    repo.create = AsyncMock(return_value=MagicMock())
    svc = AuditService(session)
    svc.repository = repo

    await svc.log(
        user_id=1,
        action=AuditAction.TERRAFORM_BINDING_UPDATED,
        target_type="terraform_binding",
        target_id=1,
        details={"updated_fields": ["name"]},
    )

    payload = repo.create.await_args.args[0]
    assert payload["action"] == AuditAction.TERRAFORM_BINDING_UPDATED


@pytest.mark.asyncio
async def test_audit_service_persists_execute_success():
    session = MagicMock()
    repo = MagicMock()
    repo.create = AsyncMock(return_value=MagicMock())
    svc = AuditService(session)
    svc.repository = repo

    await svc.log(
        user_id=None,
        action=AuditAction.EXECUTE_SUCCESS,
        target_type="approval_request",
        target_id=99,
        details={"success": True},
    )

    payload = repo.create.await_args.args[0]
    assert payload["action"] == AuditAction.EXECUTE_SUCCESS
