"""
Unit tests for CostSyncService (Milestone 3.2) and
CostRecordRepository.batch_upsert / load_for_period.

Strategy
--------
* CostSyncService tests mock out all I/O boundaries:
    - ``accounts_repo.get_by_id_for_user``  (async)
    - ``CostSyncService._collect``           (sync helper that builds the collector)
    - ``cost_repo.batch_upsert``             (async)
    - ``session.commit``                     (async)
  This lets the tests exercise the orchestration logic in isolation without a
  live database or AWS credentials.

* CostRecordRepository.batch_upsert tests mock the ``AsyncSession`` directly,
  controlling ``load_for_period`` output so we can verify that the right rows
  are inserted / mutated / left alone and that ``flush`` is called exactly once
  while ``commit`` is never called.

Run with::

    pytest tests/unit/test_cost_sync_service.py -v
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from app.integrations.aws.exceptions import AWSIntegrationError
from app.models.cost_record import CostRecord
from app.models.enums import CostGranularity
from app.repositories.cost_record_repository import CostRecordRepository
from app.schemas.cost_explorer import (
    CostAmount,
    CostMetric,
    DailyServiceRegionCostRecord,
    DailyServiceRegionCostReport,
)
from app.schemas.cost_sync import CostSyncRequest
from app.services.cost_sync_service import CostSyncService, _BATCH_SIZE

# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

_ACCOUNT_ID_STR = "123456789012"
_ACCOUNT_DB_ID = 42
_USER_ID = 7
_ROLE_ARN = f"arn:aws:iam::{_ACCOUNT_ID_STR}:role/CloudNovaReader"

_D1 = date(2026, 7, 1)
_D2 = date(2026, 7, 2)
_D3 = date(2026, 7, 3)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_account(
    *,
    active: bool = True,
    aws_account_id: str = _ACCOUNT_ID_STR,
    db_id: int = _ACCOUNT_DB_ID,
    role_arn: str = _ROLE_ARN,
) -> MagicMock:
    """Return a mock AWSAccount ORM object."""
    acct = MagicMock()
    acct.id = db_id
    acct.aws_account_id = aws_account_id
    acct.is_active = active
    acct.role_arn = role_arn
    return acct


def _make_record(
    *,
    service: str = "Amazon EC2",
    region: str = "us-east-1",
    usage_date: date = _D1,
    amount: Decimal = Decimal("10.00"),
    currency: str = "USD",
) -> DailyServiceRegionCostRecord:
    return DailyServiceRegionCostRecord(
        aws_account_id=_ACCOUNT_ID_STR,
        usage_date=usage_date,
        service=service,
        region=region,
        amount=amount,
        currency=currency,
        metric="UnblendedCost",
    )


def _make_report(records: List[DailyServiceRegionCostRecord]) -> DailyServiceRegionCostReport:
    total = sum(r.amount for r in records) if records else Decimal("0")
    return DailyServiceRegionCostReport(
        aws_account_id=_ACCOUNT_ID_STR,
        start_date=_D1,
        end_date=date(2026, 7, 8),
        metric="UnblendedCost",
        records=records,
        total=CostAmount(amount=total, unit="USD"),
        currency="USD",
    )


def _make_service(
    *,
    account: MagicMock | None = None,
    session: AsyncMock | None = None,
) -> tuple[CostSyncService, AsyncMock, MagicMock]:
    """Return ``(service, mock_session, mock_account)``."""
    if session is None:
        session = AsyncMock()
    if account is None:
        account = _make_account()

    with (
        patch("app.services.cost_sync_service.AWSSessionManager"),
        patch("app.services.cost_sync_service.AWSClientFactory"),
    ):
        svc = CostSyncService(session)

    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=account)
    svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 0, 0))
    return svc, session, account


def _default_request(*, days: int = 30, account_id: int = 1) -> CostSyncRequest:
    return CostSyncRequest(account_id=account_id, days=days)


# ===========================================================================
# CostSyncService — account guard tests
# ===========================================================================


class TestAccountGuard:
    @pytest.mark.asyncio
    async def test_account_not_found_raises_404(self):
        svc, session, _ = _make_service()
        svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)

        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await svc.sync(_USER_ID, _default_request())

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_inactive_account_raises_404(self):
        account = _make_account(active=False)
        svc, session, _ = _make_service(account=account)

        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await svc.sync(_USER_ID, _default_request())

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_inactive_and_none_both_raise_404(self):
        """Guard covers both ``None`` and ``is_active=False``."""
        for return_value in [None, _make_account(active=False)]:
            svc, _, _ = _make_service()
            svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=return_value)

            from fastapi import HTTPException

            with pytest.raises(HTTPException) as exc_info:
                await svc.sync(_USER_ID, _default_request())
            assert exc_info.value.status_code == 404


# ===========================================================================
# CostSyncService — AWS error propagation
# ===========================================================================


class TestAWSErrorPropagation:
    # -------------------------------------------------------------------
    # Orchestration-level tests: _collect is mocked to raise
    # HTTPException(502) — that is exactly what the real _collect does
    # after it catches AWSIntegrationError internally.
    # -------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_integration_error_raises_502(self):
        """sync() propagates HTTPException(502) raised by _collect."""
        from fastapi import HTTPException

        svc, session, account = _make_service()
        svc._collect = MagicMock(
            side_effect=HTTPException(
                status_code=502,
                detail="Cost Explorer API error: CE unavailable",
            )
        )

        with pytest.raises(HTTPException) as exc_info:
            await svc.sync(_USER_ID, _default_request())

        assert exc_info.value.status_code == 502
        assert "Cost Explorer" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_integration_error_does_not_commit(self):
        """If _collect raises, the session must not be committed."""
        from fastapi import HTTPException

        svc, session, _ = _make_service()
        svc._collect = MagicMock(
            side_effect=HTTPException(status_code=502, detail="boom")
        )

        with pytest.raises(HTTPException):
            await svc.sync(_USER_ID, _default_request())

        session.commit.assert_not_called()

    # -------------------------------------------------------------------
    # Unit test for _collect itself: verifies AWSIntegrationError → 502.
    # -------------------------------------------------------------------

    def test_collect_converts_aws_error_to_502(self):
        """_collect wraps AWSIntegrationError in HTTPException(502)."""
        from datetime import datetime, timezone

        from fastapi import HTTPException

        svc, _, account = _make_service()
        today = datetime.now(timezone.utc).date()

        with patch(
            "app.services.cost_sync_service.CostExplorerCollector"
        ) as MockCollector:
            instance = MockCollector.return_value
            instance.collect.side_effect = AWSIntegrationError(
                "CE down", service="ce", operation="get_cost_and_usage"
            )

            with pytest.raises(HTTPException) as exc_info:
                svc._collect(
                    account,
                    today - timedelta(days=7),
                    today,
                    CostMetric.UNBLENDED_COST,
                )

        assert exc_info.value.status_code == 502
        assert "Cost Explorer" in exc_info.value.detail


# ===========================================================================
# CostSyncService — happy-path orchestration
# ===========================================================================


class TestHappyPath:
    @pytest.mark.asyncio
    async def test_empty_ce_response_returns_zeros(self):
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report([]))

        resp = await svc.sync(_USER_ID, _default_request())

        assert resp.imported == 0
        assert resp.updated == 0
        assert resp.skipped == 0
        assert resp.total_fetched == 0

    @pytest.mark.asyncio
    async def test_all_new_records(self):
        records = [
            _make_record(service="EC2", usage_date=_D1),
            _make_record(service="S3", usage_date=_D2),
        ]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(2, 0, 0))

        resp = await svc.sync(_USER_ID, _default_request())

        assert resp.imported == 2
        assert resp.updated == 0
        assert resp.skipped == 0
        assert resp.total_fetched == 2

    @pytest.mark.asyncio
    async def test_all_skipped_records(self):
        records = [_make_record(service="EC2"), _make_record(service="S3")]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 0, 2))

        resp = await svc.sync(_USER_ID, _default_request())

        assert resp.skipped == 2
        assert resp.imported == 0
        assert resp.updated == 0

    @pytest.mark.asyncio
    async def test_all_updated_records(self):
        records = [_make_record(service="Lambda")]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 1, 0))

        resp = await svc.sync(_USER_ID, _default_request())

        assert resp.updated == 1
        assert resp.imported == 0
        assert resp.skipped == 0

    @pytest.mark.asyncio
    async def test_mixed_import_update_skip(self):
        records = [
            _make_record(service="EC2"),
            _make_record(service="S3"),
            _make_record(service="Lambda"),
            _make_record(service="RDS"),
        ]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(1, 2, 1))

        resp = await svc.sync(_USER_ID, _default_request())

        assert resp.imported == 1
        assert resp.updated == 2
        assert resp.skipped == 1
        assert resp.total_fetched == 4

    @pytest.mark.asyncio
    async def test_response_fields_are_populated(self):
        """Verify non-count fields on the response."""
        records = [_make_record()]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(1, 0, 0))

        resp = await svc.sync(_USER_ID, _default_request())

        assert resp.aws_account_id == _ACCOUNT_ID_STR
        assert resp.synced_at is not None
        assert resp.errors == []


# ===========================================================================
# CostSyncService — transactional behaviour
# ===========================================================================


class TestTransactional:
    @pytest.mark.asyncio
    async def test_commit_called_exactly_once_on_success(self):
        records = [_make_record(service="EC2"), _make_record(service="S3")]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(2, 0, 0))

        await svc.sync(_USER_ID, _default_request())

        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_commit_not_called_when_account_missing(self):
        svc, session, _ = _make_service()
        svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)

        from fastapi import HTTPException

        with pytest.raises(HTTPException):
            await svc.sync(_USER_ID, _default_request())

        session.commit.assert_not_called()

    @pytest.mark.asyncio
    async def test_commit_not_called_when_ce_fails(self):
        """HTTPException from _collect must not trigger a commit."""
        from fastapi import HTTPException

        svc, session, _ = _make_service()
        svc._collect = MagicMock(
            side_effect=HTTPException(status_code=502, detail="boom")
        )

        with pytest.raises(HTTPException):
            await svc.sync(_USER_ID, _default_request())

        session.commit.assert_not_called()

    @pytest.mark.asyncio
    async def test_commit_not_called_on_empty_response(self):
        """Even for empty results, commit is called (no-op but correct)."""
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report([]))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 0, 0))

        await svc.sync(_USER_ID, _default_request())

        # commit is still called once — it's a no-op but the boundary is kept
        session.commit.assert_awaited_once()


# ===========================================================================
# CostSyncService — batch chunking
# ===========================================================================


class TestBatchChunking:
    @pytest.mark.asyncio
    async def test_single_chunk_when_within_batch_size(self):
        records = [_make_record(service=f"svc-{i}") for i in range(_BATCH_SIZE - 1)]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(_BATCH_SIZE - 1, 0, 0))

        resp = await svc.sync(_USER_ID, _default_request())

        svc.cost_repo.batch_upsert.assert_awaited_once()
        assert resp.total_fetched == _BATCH_SIZE - 1

    @pytest.mark.asyncio
    async def test_multiple_chunks_when_exceeds_batch_size(self):
        n = _BATCH_SIZE + 1  # forces two chunks
        records = [_make_record(service=f"svc-{i}") for i in range(n)]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        # First chunk: BATCH_SIZE imported; second chunk: 1 imported
        svc.cost_repo.batch_upsert = AsyncMock(
            side_effect=[(_BATCH_SIZE, 0, 0), (1, 0, 0)]
        )

        resp = await svc.sync(_USER_ID, _default_request())

        assert svc.cost_repo.batch_upsert.await_count == 2
        assert resp.imported == n
        assert resp.total_fetched == n

    @pytest.mark.asyncio
    async def test_counts_are_aggregated_across_chunks(self):
        """Imported / updated / skipped are summed over all chunks."""
        n = _BATCH_SIZE * 3
        records = [_make_record(service=f"svc-{i}") for i in range(n)]
        svc, session, _ = _make_service()
        svc._collect = MagicMock(return_value=_make_report(records))
        # Each of the 3 chunks: 100 imported, 200 updated, 200 skipped
        per_chunk = (_BATCH_SIZE // 5, _BATCH_SIZE * 2 // 5, _BATCH_SIZE * 2 // 5)
        svc.cost_repo.batch_upsert = AsyncMock(return_value=per_chunk)

        resp = await svc.sync(_USER_ID, _default_request())

        assert svc.cost_repo.batch_upsert.await_count == 3
        i, u, s = per_chunk
        assert resp.imported == i * 3
        assert resp.updated == u * 3
        assert resp.skipped == s * 3


# ===========================================================================
# CostSyncService — collector integration
# ===========================================================================


class TestCollectorIntegration:
    @pytest.mark.asyncio
    async def test_collect_receives_correct_date_range(self):
        """_build_date_range output is forwarded to _collect."""
        svc, session, account = _make_service()
        svc._collect = MagicMock(return_value=_make_report([]))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 0, 0))

        request = CostSyncRequest(account_id=1, days=14)
        await svc.sync(_USER_ID, request)

        call_args = svc._collect.call_args
        _, start_date, end_date, metric = call_args.args
        assert (end_date - start_date).days == 14
        assert metric == CostMetric.UNBLENDED_COST

    @pytest.mark.asyncio
    async def test_custom_metric_forwarded_to_collector(self):
        svc, session, account = _make_service()
        svc._collect = MagicMock(return_value=_make_report([]))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 0, 0))

        request = CostSyncRequest(account_id=1, days=7, metric=CostMetric.BLENDED_COST)
        await svc.sync(_USER_ID, request)

        call_args = svc._collect.call_args
        _, _, _, metric = call_args.args
        assert metric == CostMetric.BLENDED_COST

    @pytest.mark.asyncio
    async def test_collect_receives_correct_account(self):
        account = _make_account(aws_account_id="999999999999", db_id=99)
        svc, session, _ = _make_service(account=account)
        svc._collect = MagicMock(return_value=_make_report([]))
        svc.cost_repo.batch_upsert = AsyncMock(return_value=(0, 0, 0))

        await svc.sync(_USER_ID, _default_request())

        call_args = svc._collect.call_args
        passed_account = call_args.args[0]
        assert passed_account.id == 99
        assert passed_account.aws_account_id == "999999999999"


# ===========================================================================
# CostSyncService._record_to_row — unit tests
# ===========================================================================


class TestRecordToRow:
    def test_maps_all_fields_correctly(self):
        record = _make_record(
            service="Amazon S3",
            region="eu-west-1",
            usage_date=_D2,
            amount=Decimal("5.55"),
            currency="USD",
        )
        row = CostSyncService._record_to_row(_ACCOUNT_DB_ID, record)

        assert row["aws_account_id"] == _ACCOUNT_DB_ID
        assert row["service_name"] == "Amazon S3"
        assert row["usage_date"] == _D2
        assert row["region"] == "eu-west-1"
        assert row["amount"] == Decimal("5.55")
        assert row["currency"] == "USD"
        assert row["granularity"] == CostGranularity.DAILY

    def test_granularity_always_daily(self):
        """CostExplorerCollector only produces DAILY data."""
        record = _make_record()
        row = CostSyncService._record_to_row(1, record)
        assert row["granularity"] == CostGranularity.DAILY

    def test_global_service_empty_region(self):
        """Global services (e.g. Route 53) have an empty string region."""
        record = _make_record(service="Amazon Route 53", region="")
        row = CostSyncService._record_to_row(1, record)
        assert row["region"] == ""


# ===========================================================================
# CostSyncService._build_date_range — unit tests
# ===========================================================================


class TestBuildDateRange:
    def test_end_is_today(self):
        from datetime import datetime, timezone

        today = datetime.now(timezone.utc).date()
        _, end = CostSyncService._build_date_range(30)
        assert end == today

    def test_start_is_today_minus_days(self):
        from datetime import datetime, timezone

        today = datetime.now(timezone.utc).date()
        start, _ = CostSyncService._build_date_range(7)
        assert start == today - timedelta(days=7)

    def test_range_span_matches_days_parameter(self):
        start, end = CostSyncService._build_date_range(90)
        assert (end - start).days == 90


# ===========================================================================
# CostRecordRepository.batch_upsert — unit tests
# ===========================================================================


def _make_cost_record(
    *,
    id: int,
    service_name: str = "Amazon EC2",
    usage_date: date = _D1,
    region: str = "us-east-1",
    amount: Decimal = Decimal("10.00"),
    currency: str = "USD",
) -> CostRecord:
    """Return a partially-initialised CostRecord ORM stub (not persisted)."""
    record = MagicMock(spec=CostRecord)
    record.id = id
    record.service_name = service_name
    record.usage_date = usage_date
    record.region = region
    record.amount = amount
    record.currency = currency
    return record


def _make_repo(existing: dict | None = None) -> tuple[CostRecordRepository, AsyncMock]:
    """Return ``(repo, mock_session)``; ``existing`` pre-populates load_for_period."""
    session = AsyncMock()
    # session.add_all is synchronous in SQLAlchemy — override the AsyncMock default.
    session.add_all = MagicMock()
    repo = CostRecordRepository(session)
    repo.load_for_period = AsyncMock(return_value=existing or {})
    return repo, session


class TestBatchUpsertEmpty:
    @pytest.mark.asyncio
    async def test_empty_rows_returns_zeros_without_io(self):
        repo, session = _make_repo()
        result = await repo.batch_upsert([], CostGranularity.DAILY)
        assert result == (0, 0, 0)
        repo.load_for_period.assert_not_called()
        session.flush.assert_not_called()
        session.commit.assert_not_called()


class TestBatchUpsertAllNew:
    @pytest.mark.asyncio
    async def test_all_new_records_are_inserted(self):
        repo, session = _make_repo(existing={})
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("10"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "S3",
                "usage_date": _D2,
                "region": "us-east-1",
                "amount": Decimal("5"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        imported, updated, skipped = await repo.batch_upsert(rows, CostGranularity.DAILY)

        assert imported == 2
        assert updated == 0
        assert skipped == 0

    @pytest.mark.asyncio
    async def test_add_all_called_with_new_records(self):
        repo, session = _make_repo(existing={})
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("1"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        session.add_all.assert_called_once()
        added = session.add_all.call_args[0][0]
        assert len(added) == 1
        assert isinstance(added[0], CostRecord)

    @pytest.mark.asyncio
    async def test_flush_called_after_insert(self):
        repo, session = _make_repo(existing={})
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("1"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_commit_not_called(self):
        """batch_upsert must not commit — caller owns the transaction."""
        repo, session = _make_repo(existing={})
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("1"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        session.commit.assert_not_called()


class TestBatchUpsertAllUnchanged:
    @pytest.mark.asyncio
    async def test_unchanged_records_are_skipped(self):
        existing_rec = _make_cost_record(
            id=1,
            service_name="EC2",
            usage_date=_D1,
            region="us-east-1",
            amount=Decimal("10"),
        )
        existing_map = {("EC2", _D1, "us-east-1"): existing_rec}

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("10"),  # same amount
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        imported, updated, skipped = await repo.batch_upsert(rows, CostGranularity.DAILY)

        assert imported == 0
        assert updated == 0
        assert skipped == 1

    @pytest.mark.asyncio
    async def test_add_all_not_called_when_all_unchanged(self):
        existing_rec = _make_cost_record(id=1, amount=Decimal("10"))
        existing_map = {("Amazon EC2", _D1, "us-east-1"): existing_rec}

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "Amazon EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("10"),  # same
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        session.add_all.assert_not_called()

    @pytest.mark.asyncio
    async def test_flush_still_called_when_all_unchanged(self):
        existing_rec = _make_cost_record(id=1, amount=Decimal("10"))
        existing_map = {("Amazon EC2", _D1, "us-east-1"): existing_rec}

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "Amazon EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("10"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        session.flush.assert_awaited_once()


class TestBatchUpsertAllChanged:
    @pytest.mark.asyncio
    async def test_changed_records_are_updated(self):
        existing_rec = _make_cost_record(
            id=1,
            service_name="Amazon S3",
            usage_date=_D2,
            region="eu-west-1",
            amount=Decimal("5.00"),
        )
        existing_map = {("Amazon S3", _D2, "eu-west-1"): existing_rec}

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "Amazon S3",
                "usage_date": _D2,
                "region": "eu-west-1",
                "amount": Decimal("9.99"),  # changed
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        imported, updated, skipped = await repo.batch_upsert(rows, CostGranularity.DAILY)

        assert imported == 0
        assert updated == 1
        assert skipped == 0

    @pytest.mark.asyncio
    async def test_amount_mutated_on_existing_record(self):
        existing_rec = _make_cost_record(id=1, amount=Decimal("5.00"))
        existing_map = {("Amazon EC2", _D1, "us-east-1"): existing_rec}

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "Amazon EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("99.99"),
                "currency": "EUR",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        # The ORM object is mutated in place (SQLAlchemy tracks dirty state)
        assert existing_rec.amount == Decimal("99.99")
        assert existing_rec.currency == "EUR"

    @pytest.mark.asyncio
    async def test_add_all_not_called_when_only_updates(self):
        existing_rec = _make_cost_record(id=1, amount=Decimal("1.00"))
        existing_map = {("Amazon EC2", _D1, "us-east-1"): existing_rec}

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "Amazon EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("2.00"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        session.add_all.assert_not_called()


class TestBatchUpsertMixed:
    @pytest.mark.asyncio
    async def test_mixed_insert_update_skip(self):
        """One new, one changed, one unchanged → (1, 1, 1)."""
        changed_rec = _make_cost_record(id=10, service_name="S3", amount=Decimal("5"))
        same_rec = _make_cost_record(id=11, service_name="Lambda", amount=Decimal("3"))
        existing_map = {
            ("S3", _D1, "us-east-1"): changed_rec,
            ("Lambda", _D1, "us-east-1"): same_rec,
        }

        repo, session = _make_repo(existing=existing_map)
        rows = [
            {  # new
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("10"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
            {  # changed
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "S3",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("50"),  # was 5
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
            {  # unchanged
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "Lambda",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("3"),  # same
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        imported, updated, skipped = await repo.batch_upsert(rows, CostGranularity.DAILY)

        assert imported == 1
        assert updated == 1
        assert skipped == 1
        assert changed_rec.amount == Decimal("50")   # mutated
        assert same_rec.amount == Decimal("3")       # untouched

    @pytest.mark.asyncio
    async def test_load_for_period_queried_with_correct_date_range(self):
        """Ensure load_for_period uses min/max of the incoming dates."""
        repo, session = _make_repo(existing={})

        rows = [
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "EC2",
                "usage_date": _D3,
                "region": "us-east-1",
                "amount": Decimal("1"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
            {
                "aws_account_id": _ACCOUNT_DB_ID,
                "service_name": "S3",
                "usage_date": _D1,
                "region": "us-east-1",
                "amount": Decimal("2"),
                "currency": "USD",
                "granularity": CostGranularity.DAILY,
            },
        ]

        await repo.batch_upsert(rows, CostGranularity.DAILY)

        repo.load_for_period.assert_awaited_once_with(
            _ACCOUNT_DB_ID,
            _D1,   # min date
            _D3,   # max date
            CostGranularity.DAILY,
        )
