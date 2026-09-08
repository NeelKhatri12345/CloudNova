"""
Unit tests for ``app.core.cost_sync_scheduler``.

Strategy
--------
* All I/O boundaries (DB session, CostExplorerCollector, asyncio.sleep) are
  mocked so tests run without a database or AWS credentials.
* The module-level ``_SYNC_STATE`` dict and ``_cost_scheduler`` singleton are
  reset before and after every test via an ``autouse`` fixture to prevent
  cross-test pollution.
* Retry behaviour is validated by controlling how many times a mocked
  ``_run_cost_sync_for_account`` raises before succeeding (or always raises).

Run with::

    pytest tests/unit/test_cost_sync_scheduler.py -v
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

# ---------------------------------------------------------------------------
# Module under test
# ---------------------------------------------------------------------------
import app.core.cost_sync_scheduler as mod
from app.core.cost_sync_scheduler import (
    CostSyncState,
    CostSyncStatus,
    get_all_sync_states,
    get_cost_scheduler,
    get_cost_sync_scheduler_status,
    get_sync_state,
    _run_cost_sync_for_account,
    _sync_all_accounts_cost,
    _sync_single_account_cost,
)


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _make_account(
    *,
    db_id: int = 1,
    aws_account_id: str = "111122223333",
    role_arn: str = "arn:aws:iam::111122223333:role/CloudNovaRole",
    is_active: bool = True,
) -> MagicMock:
    acct = MagicMock()
    acct.id = db_id
    acct.aws_account_id = aws_account_id
    acct.role_arn = role_arn
    acct.is_active = is_active
    return acct


def _make_async_session(account: Optional[MagicMock] = None) -> AsyncMock:
    """Build a mock ``AsyncSession`` that acts as an async context manager."""
    session = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.get = AsyncMock(return_value=account)
    session.commit = AsyncMock()
    session.execute = AsyncMock()
    return session


@pytest.fixture(autouse=True)
def _reset_module_state():
    """Reset shared module-level state before and after every test."""
    mod._SYNC_STATE.clear()
    mod._cost_scheduler = None
    yield
    mod._SYNC_STATE.clear()
    mod._cost_scheduler = None


# ===========================================================================
# CostSyncStatus enum
# ===========================================================================


class TestCostSyncStatus:
    def test_values(self):
        assert CostSyncStatus.PENDING == "pending"
        assert CostSyncStatus.RUNNING == "running"
        assert CostSyncStatus.SUCCESS == "success"
        assert CostSyncStatus.FAILED == "failed"

    def test_is_str(self):
        # The enum inherits from str so it can be JSON-serialised directly.
        assert isinstance(CostSyncStatus.SUCCESS, str)


# ===========================================================================
# CostSyncState dataclass
# ===========================================================================


class TestCostSyncState:
    def test_defaults(self):
        state = CostSyncState(account_db_id=7, aws_account_id="000000000001")
        assert state.status is CostSyncStatus.PENDING
        assert state.last_sync_at is None
        assert state.last_success_at is None
        assert state.last_error is None
        assert state.sync_count == 0
        assert state.fail_count == 0
        assert state.consecutive_failures == 0

    def test_explicit_fields(self):
        now = datetime.now(timezone.utc)
        state = CostSyncState(
            account_db_id=42,
            aws_account_id="123456789012",
            status=CostSyncStatus.SUCCESS,
            last_sync_at=now,
            last_success_at=now,
            sync_count=5,
            fail_count=2,
            consecutive_failures=0,
        )
        assert state.sync_count == 5
        assert state.status is CostSyncStatus.SUCCESS


# ===========================================================================
# get_sync_state / get_all_sync_states
# ===========================================================================


class TestSyncStateAccessors:
    def test_get_sync_state_missing(self):
        assert get_sync_state(99) is None

    def test_get_sync_state_present(self):
        state = CostSyncState(account_db_id=1, aws_account_id="111")
        mod._SYNC_STATE[1] = state
        assert get_sync_state(1) is state

    def test_get_all_sync_states_empty(self):
        assert get_all_sync_states() == {}

    def test_get_all_sync_states_returns_copy(self):
        mod._SYNC_STATE[1] = CostSyncState(account_db_id=1, aws_account_id="aaa")
        snapshot = get_all_sync_states()
        assert len(snapshot) == 1
        # Mutating snapshot must not affect the real store
        snapshot[2] = CostSyncState(account_db_id=2, aws_account_id="bbb")
        assert 2 not in mod._SYNC_STATE


# ===========================================================================
# get_cost_scheduler
# ===========================================================================


class TestGetCostScheduler:
    def test_creates_scheduler_on_first_call(self):
        s1 = get_cost_scheduler()
        assert s1 is not None

    def test_returns_same_instance(self):
        s1 = get_cost_scheduler()
        s2 = get_cost_scheduler()
        assert s1 is s2

    def test_job_defaults(self):
        s = get_cost_scheduler()
        defaults = s._job_defaults
        assert defaults.get("coalesce") is True
        assert defaults.get("max_instances") == 1
        assert defaults.get("misfire_grace_time") == 600


# ===========================================================================
# get_cost_sync_scheduler_status
# ===========================================================================


class TestGetCostSyncSchedulerStatus:
    def test_shape_when_not_running(self):
        status = get_cost_sync_scheduler_status()
        assert "running" in status
        assert "job_count" in status
        assert "jobs" in status
        assert "account_sync_states" in status
        assert status["running"] is False
        assert status["job_count"] == 0

    def test_account_sync_states_included(self):
        mod._SYNC_STATE[7] = CostSyncState(
            account_db_id=7,
            aws_account_id="999888777666",
            status=CostSyncStatus.SUCCESS,
            sync_count=3,
        )
        status = get_cost_sync_scheduler_status()
        assert 7 in status["account_sync_states"]
        entry = status["account_sync_states"][7]
        assert entry["status"] == "success"
        assert entry["sync_count"] == 3
        assert entry["aws_account_id"] == "999888777666"

    def test_null_timestamps_when_never_run(self):
        mod._SYNC_STATE[5] = CostSyncState(account_db_id=5, aws_account_id="abc")
        status = get_cost_sync_scheduler_status()
        entry = status["account_sync_states"][5]
        assert entry["last_sync_at"] is None
        assert entry["last_success_at"] is None
        assert entry["last_error"] is None

    def test_timestamps_serialised_as_iso_strings(self):
        now = datetime(2026, 8, 6, 12, 0, 0, tzinfo=timezone.utc)
        mod._SYNC_STATE[3] = CostSyncState(
            account_db_id=3,
            aws_account_id="xxx",
            last_sync_at=now,
            last_success_at=now,
        )
        status = get_cost_sync_scheduler_status()
        entry = status["account_sync_states"][3]
        assert entry["last_sync_at"] == now.isoformat()
        assert entry["last_success_at"] == now.isoformat()


# ===========================================================================
# _sync_single_account_cost — success path
# ===========================================================================


class TestSyncSingleAccountCostSuccess:
    """Account syncs on the first attempt; state transitions to SUCCESS."""

    @pytest.mark.asyncio
    async def test_returns_true_on_success(self):
        account = _make_account(db_id=1, aws_account_id="111122223333")
        session = _make_async_session(account)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                new=AsyncMock(
                    return_value={"imported": 10, "updated": 2, "skipped": 0}
                ),
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=3,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            result = await _sync_single_account_cost(1)

        assert result is True

    @pytest.mark.asyncio
    async def test_state_transitions_to_success(self):
        account = _make_account(db_id=2)
        session = _make_async_session(account)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                new=AsyncMock(
                    return_value={"imported": 5, "updated": 0, "skipped": 1}
                ),
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=3,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            await _sync_single_account_cost(2)

        state = mod._SYNC_STATE[2]
        assert state.status is CostSyncStatus.SUCCESS
        assert state.sync_count == 1
        assert state.consecutive_failures == 0
        assert state.last_error is None
        assert state.last_success_at is not None
        assert state.last_sync_at is not None

    @pytest.mark.asyncio
    async def test_state_initialized_if_missing(self):
        """First sync for an account creates a CostSyncState entry."""
        account = _make_account(db_id=9, aws_account_id="987654321098")
        session = _make_async_session(account)

        assert 9 not in mod._SYNC_STATE

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                new=AsyncMock(return_value={"imported": 0, "updated": 0, "skipped": 0}),
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=1,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            await _sync_single_account_cost(9)

        assert 9 in mod._SYNC_STATE
        assert mod._SYNC_STATE[9].aws_account_id == "987654321098"

    @pytest.mark.asyncio
    async def test_consecutive_failures_reset_on_success(self):
        """Pre-existing consecutive_failures resets to 0 after a successful sync."""
        account = _make_account(db_id=3)
        mod._SYNC_STATE[3] = CostSyncState(
            account_db_id=3,
            aws_account_id=account.aws_account_id,
            consecutive_failures=5,
            fail_count=5,
            status=CostSyncStatus.FAILED,
        )
        session = _make_async_session(account)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                new=AsyncMock(return_value={"imported": 1, "updated": 0, "skipped": 0}),
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=3,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            result = await _sync_single_account_cost(3)

        assert result is True
        state = mod._SYNC_STATE[3]
        assert state.consecutive_failures == 0
        assert state.fail_count == 5   # historical count preserved
        assert state.sync_count == 1


# ===========================================================================
# _sync_single_account_cost — account not found / inactive
# ===========================================================================


class TestSyncSingleAccountCostSkip:
    @pytest.mark.asyncio
    async def test_returns_true_when_account_not_found(self):
        session = _make_async_session(account=None)  # session.get returns None

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=3,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            result = await _sync_single_account_cost(999)

        assert result is True

    @pytest.mark.asyncio
    async def test_returns_true_when_account_inactive(self):
        account = _make_account(db_id=4, is_active=False)
        session = _make_async_session(account)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=3,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            result = await _sync_single_account_cost(4)

        assert result is True


# ===========================================================================
# _sync_single_account_cost — retry behaviour
# ===========================================================================


class TestSyncSingleAccountCostRetry:
    @pytest.mark.asyncio
    async def test_retries_on_transient_failure_then_succeeds(self):
        """Two failures followed by success → result True, correct state."""
        account = _make_account(db_id=5)
        session = _make_async_session(account)

        call_count = 0

        async def _flaky(*_args, **_kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise RuntimeError("transient AWS error")
            return {"imported": 7, "updated": 0, "skipped": 0}

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                side_effect=_flaky,
            ),
            patch(
                "app.core.cost_sync_scheduler.asyncio.sleep",
                new=AsyncMock(),
            ),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=3,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            result = await _sync_single_account_cost(5)

        assert result is True
        state = mod._SYNC_STATE[5]
        assert state.status is CostSyncStatus.SUCCESS
        assert state.fail_count == 2      # two failures recorded
        assert state.sync_count == 1      # one eventual success
        assert state.consecutive_failures == 0

    @pytest.mark.asyncio
    async def test_sleep_called_between_retries(self):
        """asyncio.sleep must be called (max_retries) times on repeated failures."""
        account = _make_account(db_id=6)
        session = _make_async_session(account)
        sleep_mock = AsyncMock()
        max_retries = 2

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                side_effect=RuntimeError("boom"),
            ),
            patch("app.core.cost_sync_scheduler.asyncio.sleep", new=sleep_mock),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=max_retries,
                    COST_SYNC_RETRY_DELAY_SECONDS=5,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            await _sync_single_account_cost(6)

        # sleep called once per retry (not after the final attempt)
        assert sleep_mock.call_count == max_retries
        sleep_mock.assert_called_with(5)

    @pytest.mark.asyncio
    async def test_exhausts_retries_returns_false(self):
        """When all retries fail the function returns False."""
        account = _make_account(db_id=7)
        session = _make_async_session(account)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                side_effect=RuntimeError("permanent failure"),
            ),
            patch("app.core.cost_sync_scheduler.asyncio.sleep", new=AsyncMock()),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=2,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            result = await _sync_single_account_cost(7)

        assert result is False

    @pytest.mark.asyncio
    async def test_state_transitions_to_failed_after_retries(self):
        account = _make_account(db_id=8)
        session = _make_async_session(account)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                side_effect=ValueError("bad data"),
            ),
            patch("app.core.cost_sync_scheduler.asyncio.sleep", new=AsyncMock()),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=1,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            await _sync_single_account_cost(8)

        state = mod._SYNC_STATE[8]
        assert state.status is CostSyncStatus.FAILED
        assert state.last_error == "bad data"
        assert state.fail_count == 2     # 1 initial + 1 retry
        assert state.consecutive_failures == 2
        assert state.sync_count == 0

    @pytest.mark.asyncio
    async def test_fail_count_accumulates_across_retries(self):
        """Each failed attempt increments fail_count (not just the last one)."""
        account = _make_account(db_id=10)
        session = _make_async_session(account)
        max_retries = 3

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._run_cost_sync_for_account",
                side_effect=RuntimeError("oops"),
            ),
            patch("app.core.cost_sync_scheduler.asyncio.sleep", new=AsyncMock()),
            patch(
                "app.core.cost_sync_scheduler.get_settings",
                return_value=MagicMock(
                    COST_SYNC_MAX_RETRIES=max_retries,
                    COST_SYNC_RETRY_DELAY_SECONDS=1,
                    COST_SYNC_DAYS_LOOKBACK=30,
                ),
            ),
        ):
            await _sync_single_account_cost(10)

        # total attempts = max_retries + 1
        assert mod._SYNC_STATE[10].fail_count == max_retries + 1


# ===========================================================================
# _sync_all_accounts_cost
# ===========================================================================


class TestSyncAllAccountsCost:
    @pytest.mark.asyncio
    async def test_no_accounts_logs_and_returns(self):
        """When there are no active accounts, the function exits silently."""
        session = _make_async_session()
        # session.execute returns scalars().all() → []
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=mock_result)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._sync_single_account_cost",
                new=AsyncMock(),
            ) as mock_single,
        ):
            await _sync_all_accounts_cost()

        mock_single.assert_not_called()

    @pytest.mark.asyncio
    async def test_calls_sync_for_each_account(self):
        account_ids = [1, 2, 3]
        session = _make_async_session()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = account_ids
        session.execute = AsyncMock(return_value=mock_result)

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._sync_single_account_cost",
                new=AsyncMock(return_value=True),
            ) as mock_single,
        ):
            await _sync_all_accounts_cost()

        assert mock_single.call_count == 3
        mock_single.assert_any_call(1)
        mock_single.assert_any_call(2)
        mock_single.assert_any_call(3)

    @pytest.mark.asyncio
    async def test_counts_succeeded_and_failed(self):
        """Verify that per-account outcomes are tallied correctly."""
        session = _make_async_session()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [10, 20, 30]
        session.execute = AsyncMock(return_value=mock_result)

        # account 20 fails; the rest succeed
        async def _side_effect(acct_id: int) -> bool:
            return acct_id != 20

        with (
            patch(
                "app.core.cost_sync_scheduler.AsyncSessionLocal",
                return_value=session,
            ),
            patch(
                "app.core.cost_sync_scheduler._sync_single_account_cost",
                side_effect=_side_effect,
            ),
        ):
            # Just confirm it completes without raising
            await _sync_all_accounts_cost()


# ===========================================================================
# _run_cost_sync_for_account
# ===========================================================================


class TestRunCostSyncForAccount:
    """Verify that _run_cost_sync_for_account calls collector + repo correctly."""

    @pytest.mark.asyncio
    async def test_passes_correct_date_range_to_collector(self):
        account = _make_account(db_id=1, aws_account_id="000011112222")
        session = _make_async_session(account)
        days = 14

        mock_report = MagicMock()
        mock_report.records = []

        mock_collector_instance = MagicMock()
        mock_collector_instance.collect = MagicMock(return_value=mock_report)
        mock_collector_cls = MagicMock(return_value=mock_collector_instance)

        mock_repo_instance = AsyncMock()
        mock_repo_instance.batch_upsert = AsyncMock(return_value=(0, 0, 0))
        mock_repo_cls = MagicMock(return_value=mock_repo_instance)

        with (
            patch(
                "app.core.cost_sync_scheduler.CostExplorerCollector",
                mock_collector_cls,
            ),
            patch(
                "app.core.cost_sync_scheduler.CostRecordRepository",
                mock_repo_cls,
            ),
        ):
            await _run_cost_sync_for_account(session, account, days)

        call_kwargs = mock_collector_instance.collect.call_args
        today = datetime.now(timezone.utc).date()
        from datetime import timedelta

        expected_start = today - timedelta(days=days)
        assert call_kwargs.kwargs["start_date"] == expected_start
        assert call_kwargs.kwargs["end_date"] == today
        assert call_kwargs.kwargs["aws_account_id"] == account.aws_account_id

    @pytest.mark.asyncio
    async def test_converts_records_to_correct_row_dicts(self):
        account = _make_account(db_id=2, aws_account_id="555566667777")
        session = _make_async_session(account)

        rec = MagicMock()
        rec.service = "Amazon EC2"
        rec.usage_date = date(2026, 8, 1)
        rec.region = "us-east-1"
        rec.amount = Decimal("42.50")
        rec.currency = "USD"

        mock_report = MagicMock()
        mock_report.records = [rec]

        mock_collector_instance = MagicMock()
        mock_collector_instance.collect = MagicMock(return_value=mock_report)

        captured_rows: list = []

        async def _capture_batch_upsert(rows, granularity):
            captured_rows.extend(rows)
            return (1, 0, 0)

        mock_repo_instance = AsyncMock()
        mock_repo_instance.batch_upsert = _capture_batch_upsert

        with (
            patch(
                "app.core.cost_sync_scheduler.CostExplorerCollector",
                return_value=mock_collector_instance,
            ),
            patch(
                "app.core.cost_sync_scheduler.CostRecordRepository",
                return_value=mock_repo_instance,
            ),
        ):
            await _run_cost_sync_for_account(session, account, 30)

        assert len(captured_rows) == 1
        row = captured_rows[0]
        assert row["aws_account_id"] == account.id  # FK is the integer PK
        assert row["service_name"] == "Amazon EC2"
        assert row["usage_date"] == date(2026, 8, 1)
        assert row["region"] == "us-east-1"
        assert row["amount"] == Decimal("42.50")
        assert row["currency"] == "USD"

    @pytest.mark.asyncio
    async def test_commits_session_after_upsert(self):
        account = _make_account(db_id=3)
        session = _make_async_session(account)

        mock_report = MagicMock()
        mock_report.records = []

        mock_collector_instance = MagicMock()
        mock_collector_instance.collect = MagicMock(return_value=mock_report)

        mock_repo_instance = AsyncMock()
        mock_repo_instance.batch_upsert = AsyncMock(return_value=(0, 0, 0))

        with (
            patch(
                "app.core.cost_sync_scheduler.CostExplorerCollector",
                return_value=mock_collector_instance,
            ),
            patch(
                "app.core.cost_sync_scheduler.CostRecordRepository",
                return_value=mock_repo_instance,
            ),
        ):
            await _run_cost_sync_for_account(session, account, 30)

        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_returns_import_update_skip_counts(self):
        account = _make_account(db_id=4)
        session = _make_async_session(account)

        mock_report = MagicMock()
        mock_report.records = []

        mock_collector_instance = MagicMock()
        mock_collector_instance.collect = MagicMock(return_value=mock_report)

        mock_repo_instance = AsyncMock()
        mock_repo_instance.batch_upsert = AsyncMock(return_value=(5, 3, 1))

        with (
            patch(
                "app.core.cost_sync_scheduler.CostExplorerCollector",
                return_value=mock_collector_instance,
            ),
            patch(
                "app.core.cost_sync_scheduler.CostRecordRepository",
                return_value=mock_repo_instance,
            ),
        ):
            result = await _run_cost_sync_for_account(session, account, 30)

        assert result == {"imported": 5, "updated": 3, "skipped": 1}

    @pytest.mark.asyncio
    async def test_builds_assume_role_config_from_account(self):
        account = _make_account(
            db_id=5,
            aws_account_id="112233445566",
            role_arn="arn:aws:iam::112233445566:role/TestRole",
        )
        session = _make_async_session(account)

        mock_report = MagicMock()
        mock_report.records = []

        mock_collector_instance = MagicMock()
        mock_collector_instance.collect = MagicMock(return_value=mock_report)
        mock_collector_cls = MagicMock(return_value=mock_collector_instance)

        mock_repo_instance = AsyncMock()
        mock_repo_instance.batch_upsert = AsyncMock(return_value=(0, 0, 0))

        with (
            patch(
                "app.core.cost_sync_scheduler.CostExplorerCollector",
                mock_collector_cls,
            ),
            patch(
                "app.core.cost_sync_scheduler.CostRecordRepository",
                return_value=mock_repo_instance,
            ),
            patch("app.core.cost_sync_scheduler.AWSSessionManager"),
            patch("app.core.cost_sync_scheduler.AWSClientFactory"),
        ):
            await _run_cost_sync_for_account(session, account, 30)

        # The collector was instantiated once
        assert mock_collector_cls.call_count == 1
        _, init_kwargs = mock_collector_cls.call_args
        assume_cfg = init_kwargs.get("assume_role_config")
        if assume_cfg is None:
            # positional — grab second arg
            assume_cfg = mock_collector_cls.call_args.args[1]
        assert assume_cfg.role_arn == account.role_arn


# ===========================================================================
# start_cost_sync_scheduler
# ===========================================================================


class TestStartCostSyncScheduler:
    @pytest.mark.asyncio
    async def test_no_op_when_disabled(self):
        settings = MagicMock(COST_SYNC_ENABLED=False)
        with patch("app.core.cost_sync_scheduler.get_settings", return_value=settings):
            # Does not raise, does not start a scheduler
            await mod.start_cost_sync_scheduler()
        # Scheduler stays unset
        assert mod._cost_scheduler is None or not mod._cost_scheduler.running

    @pytest.mark.asyncio
    async def test_registers_job_when_enabled(self):
        settings = MagicMock(
            COST_SYNC_ENABLED=True,
            COST_SYNC_INTERVAL_MINUTES=30,
        )

        fake_scheduler = MagicMock()
        fake_scheduler.running = False

        with (
            patch("app.core.cost_sync_scheduler.get_settings", return_value=settings),
            patch(
                "app.core.cost_sync_scheduler.get_cost_scheduler",
                return_value=fake_scheduler,
            ),
        ):
            await mod.start_cost_sync_scheduler()

        fake_scheduler.add_job.assert_called_once()
        fake_scheduler.start.assert_called_once()


# ===========================================================================
# stop_cost_sync_scheduler
# ===========================================================================


class TestStopCostSyncScheduler:
    @pytest.mark.asyncio
    async def test_shuts_down_running_scheduler(self):
        fake_scheduler = MagicMock()
        fake_scheduler.running = True

        with patch(
            "app.core.cost_sync_scheduler.get_cost_scheduler",
            return_value=fake_scheduler,
        ):
            await mod.stop_cost_sync_scheduler()

        fake_scheduler.shutdown.assert_called_once_with(wait=False)

    @pytest.mark.asyncio
    async def test_no_op_when_not_running(self):
        fake_scheduler = MagicMock()
        fake_scheduler.running = False

        with patch(
            "app.core.cost_sync_scheduler.get_cost_scheduler",
            return_value=fake_scheduler,
        ):
            await mod.stop_cost_sync_scheduler()

        fake_scheduler.shutdown.assert_not_called()


# ===========================================================================
# trigger_cost_sync_for_account
# ===========================================================================


class TestTriggerCostSyncForAccount:
    @pytest.mark.asyncio
    async def test_adds_job_to_scheduler(self):
        fake_scheduler = MagicMock()
        fake_scheduler.running = True
        fake_scheduler.get_job.return_value = None  # no existing job

        with patch(
            "app.core.cost_sync_scheduler.get_cost_scheduler",
            return_value=fake_scheduler,
        ):
            job_id = await mod.trigger_cost_sync_for_account(42)

        assert job_id == "cost_sync_manual_42"
        fake_scheduler.add_job.assert_called_once()

    @pytest.mark.asyncio
    async def test_skips_duplicate_trigger(self):
        fake_scheduler = MagicMock()
        fake_scheduler.running = True
        fake_scheduler.get_job.return_value = MagicMock()  # job already exists

        with patch(
            "app.core.cost_sync_scheduler.get_cost_scheduler",
            return_value=fake_scheduler,
        ):
            job_id = await mod.trigger_cost_sync_for_account(42)

        assert job_id == "cost_sync_manual_42"
        fake_scheduler.add_job.assert_not_called()

    @pytest.mark.asyncio
    async def test_auto_starts_scheduler_if_not_running(self):
        fake_scheduler = MagicMock()
        fake_scheduler.running = False
        fake_scheduler.get_job.return_value = None

        with patch(
            "app.core.cost_sync_scheduler.get_cost_scheduler",
            return_value=fake_scheduler,
        ):
            await mod.trigger_cost_sync_for_account(7)

        fake_scheduler.start.assert_called_once()
