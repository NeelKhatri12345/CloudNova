"""
Unit tests for AWSAccountService connect/disconnect/reconnect logic.

Verifies that duplicate detection respects ``is_active`` and that
reconnecting a soft-deleted account reactivates the existing row.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.aws_account import AWSAccount
from app.models.user import User
from app.schemas.aws_account import AWSAccountConnect
from app.services.aws_account_service import AWSAccountService

_ACCOUNT_ID = "476646938431"
_ROLE_ARN = f"arn:aws:iam::{_ACCOUNT_ID}:role/CloudNovaAccessRole"
_REGION = "us-east-1"


def _make_user(user_id: int = 1) -> User:
    user = MagicMock(spec=User)
    user.id = user_id
    return user


def _make_account(
    *,
    db_id: int = 10,
    user_id: int = 1,
    aws_account_id: str = _ACCOUNT_ID,
    is_active: bool = True,
    role_arn: str = _ROLE_ARN,
) -> AWSAccount:
    account = MagicMock(spec=AWSAccount)
    account.id = db_id
    account.user_id = user_id
    account.aws_account_id = aws_account_id
    account.is_active = is_active
    account.role_arn = role_arn
    account.account_name = "test-alias"
    account.default_region = _REGION
    return account


def _make_service() -> tuple[AWSAccountService, AsyncMock, MagicMock]:
    session = AsyncMock()
    service = AWSAccountService(session)
    service.aws_accounts_repo = AsyncMock()
    service._session_manager = MagicMock()
    return service, session, service.aws_accounts_repo


@pytest.mark.asyncio
async def test_check_duplicate_rejects_active_account():
    service, _, repo = _make_service()
    repo.get_by_aws_account_id.return_value = _make_account(is_active=True)

    with pytest.raises(HTTPException) as exc_info:
        await service._check_duplicate_account(user_id=1, aws_account_id=_ACCOUNT_ID)

    assert exc_info.value.status_code == 409
    assert "already connected" in exc_info.value.detail
    repo.get_by_aws_account_id.assert_awaited_once_with(
        _ACCOUNT_ID,
        user_id=1,
        active_only=True,
    )


@pytest.mark.asyncio
async def test_check_duplicate_allows_inactive_account():
    service, _, repo = _make_service()
    repo.get_by_aws_account_id.return_value = None

    await service._check_duplicate_account(user_id=1, aws_account_id=_ACCOUNT_ID)

    repo.get_by_aws_account_id.assert_awaited_once_with(
        _ACCOUNT_ID,
        user_id=1,
        active_only=True,
    )


@pytest.mark.asyncio
async def test_save_or_reactivate_creates_new_when_no_existing():
    service, _, repo = _make_service()
    repo.get_by_aws_account_id.return_value = None
    created = _make_account()
    repo.create.return_value = created

    result = await service._save_or_reactivate_aws_account(
        user=_make_user(),
        aws_account_id=_ACCOUNT_ID,
        account_alias="alias",
        role_arn=_ROLE_ARN,
        region=_REGION,
    )

    assert result is created
    repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_save_or_reactivate_revives_inactive_account():
    service, _, repo = _make_service()
    inactive = _make_account(is_active=False)
    reactivated = _make_account(is_active=True)
    repo.get_by_aws_account_id.return_value = inactive
    repo.update.return_value = reactivated

    result = await service._save_or_reactivate_aws_account(
        user=_make_user(),
        aws_account_id=_ACCOUNT_ID,
        account_alias="new-alias",
        role_arn=_ROLE_ARN,
        region="eu-west-1",
    )

    assert result is reactivated
    repo.update.assert_awaited_once_with(
        inactive.id,
        {
            "is_active": True,
            "account_name": "new-alias",
            "role_arn": _ROLE_ARN,
            "default_region": "eu-west-1",
        },
    )
    repo.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_rejects_active_duplicate():
    service, _, repo = _make_service()
    user = _make_user()

    with patch(
        "app.services.aws_account_service.run_blocking",
        new=AsyncMock(return_value=(_ACCOUNT_ID, "alias")),
    ), patch.object(
        service,
        "_check_duplicate_account",
        new=AsyncMock(
            side_effect=HTTPException(
                status_code=409,
                detail=f"AWS account {_ACCOUNT_ID} is already connected",
            )
        ),
    ), patch.object(
        service, "_save_or_reactivate_aws_account", new=AsyncMock()
    ) as save_mock:
        with pytest.raises(HTTPException) as exc_info:
            await service.connect_aws_account(
                user,
                AWSAccountConnect(role_arn=_ROLE_ARN, region=_REGION),
            )

    assert exc_info.value.status_code == 409
    save_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_reactivates_after_disconnect():
    service, _, repo = _make_service()
    user = _make_user()
    reactivated = _make_account(is_active=True)

    with patch(
        "app.services.aws_account_service.run_blocking",
        new=AsyncMock(return_value=(_ACCOUNT_ID, "alias")),
    ), patch.object(service, "_check_duplicate_account", new=AsyncMock()), patch.object(
        service,
        "_save_or_reactivate_aws_account",
        new=AsyncMock(return_value=reactivated),
    ) as save_mock:
        response = await service.connect_aws_account(
            user,
            AWSAccountConnect(role_arn=_ROLE_ARN, region=_REGION),
        )

    save_mock.assert_awaited_once()
    assert response.account_id == _ACCOUNT_ID
    assert response.status == "connected"


@pytest.mark.asyncio
async def test_disconnect_marks_account_inactive():
    service, _, repo = _make_service()
    account = _make_account(is_active=True)
    repo.get_by_id_for_user.return_value = account

    result = await service.disconnect_aws_account(_make_user(), account.id)

    assert result is True
    repo.update.assert_awaited_once_with(account.id, {"is_active": False})
    service.session_manager.clear_cached_sessions.assert_called_once_with(role_arn=account.role_arn)


@pytest.mark.asyncio
async def test_disconnect_rejects_missing_or_inactive_account():
    service, _, repo = _make_service()
    repo.get_by_id_for_user.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.disconnect_aws_account(_make_user(), 99)

    assert exc_info.value.status_code == 404

    inactive = _make_account(is_active=False)
    repo.get_by_id_for_user.return_value = inactive

    with pytest.raises(HTTPException) as exc_info:
        await service.disconnect_aws_account(_make_user(), inactive.id)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_list_aws_accounts_returns_active_only():
    service, _, repo = _make_service()
    active = _make_account(is_active=True)
    repo.list_by_user_id.return_value = [active]

    accounts = await service.list_aws_accounts(_make_user())

    assert accounts == [active]
    repo.list_by_user_id.assert_awaited_once_with(1, active_only=True)
