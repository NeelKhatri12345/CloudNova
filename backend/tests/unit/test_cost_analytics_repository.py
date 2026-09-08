"""
Unit tests for CostAnalyticsRepository.

Strategy
--------
All tests mock ``AsyncSession.execute`` so no real database is required.
The mock returns a pre-built ``MagicMock`` whose ``.scalar_one()`` or
``.all()`` method yields controlled data, letting us verify:

  1. Correct *result transformation* (typing, Decimal conversion, ordering).
  2. Correct *edge-case handling* (empty tables, zero grand totals, single rows).
  3. That ``execute`` is called exactly once per method (no N+1 queries).
  4. That the NamedTuple row types have the expected fields and types.

We do NOT inspect the SQL string — we trust SQLAlchemy for query generation
and test the behaviour of the Python layer around it.

Run with::

    pytest tests/unit/test_cost_analytics_repository.py -v
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from app.repositories.cost_analytics_repository import (
    BreakdownRow,
    CostAnalyticsRepository,
    DailyTrendRow,
    MonthlyTrendRow,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_ACCOUNT_DB_ID = 42
_START = date(2026, 7, 1)
_END = date(2026, 7, 31)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_repo() -> tuple[CostAnalyticsRepository, AsyncMock]:
    """Return ``(repo, mock_session)``."""
    session = AsyncMock()
    return CostAnalyticsRepository(session), session


def _scalar_result(value: Any) -> MagicMock:
    """Mock a SQLAlchemy result whose scalar_one() returns *value*."""
    result = MagicMock()
    result.scalar_one.return_value = value
    return result


def _rows_result(rows: list) -> MagicMock:
    """Mock a SQLAlchemy result whose all() returns *rows*."""
    result = MagicMock()
    result.all.return_value = rows
    return result


# ===========================================================================
# DailyTrendRow — NamedTuple contract
# ===========================================================================


class TestDailyTrendRow:
    def test_fields(self):
        row = DailyTrendRow(usage_date=_START, total_amount=Decimal("10"))
        assert row.usage_date == _START
        assert row.total_amount == Decimal("10")

    def test_is_named_tuple(self):
        row = DailyTrendRow(usage_date=_START, total_amount=Decimal("5"))
        assert row[0] == _START
        assert row[1] == Decimal("5")


# ===========================================================================
# MonthlyTrendRow — NamedTuple contract
# ===========================================================================


class TestMonthlyTrendRow:
    def test_fields(self):
        row = MonthlyTrendRow(year=2026, month=7, total_amount=Decimal("500"))
        assert row.year == 2026
        assert row.month == 7
        assert row.total_amount == Decimal("500")

    def test_label_property(self):
        row = MonthlyTrendRow(year=2026, month=7, total_amount=Decimal("0"))
        assert row.label == "2026-07"

    def test_label_zero_pads_month(self):
        row = MonthlyTrendRow(year=2026, month=1, total_amount=Decimal("0"))
        assert row.label == "2026-01"

    def test_is_named_tuple(self):
        row = MonthlyTrendRow(year=2026, month=7, total_amount=Decimal("100"))
        assert row[0] == 2026
        assert row[1] == 7
        assert row[2] == Decimal("100")


# ===========================================================================
# BreakdownRow — NamedTuple contract
# ===========================================================================


class TestBreakdownRow:
    def test_fields(self):
        row = BreakdownRow(
            name="Amazon EC2",
            total_amount=Decimal("80"),
            percentage=Decimal("80.00"),
        )
        assert row.name == "Amazon EC2"
        assert row.total_amount == Decimal("80")
        assert row.percentage == Decimal("80.00")

    def test_is_named_tuple(self):
        row = BreakdownRow(name="S3", total_amount=Decimal("20"), percentage=Decimal("20.00"))
        assert row[0] == "S3"
        assert row[1] == Decimal("20")
        assert row[2] == Decimal("20.00")


# ===========================================================================
# CostAnalyticsRepository.total_cost
# ===========================================================================


class TestTotalCost:
    @pytest.mark.asyncio
    async def test_returns_decimal(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_scalar_result(Decimal("123.45")))

        result = await repo.total_cost(_ACCOUNT_DB_ID, _START, _END)

        assert result == Decimal("123.45")
        assert isinstance(result, Decimal)

    @pytest.mark.asyncio
    async def test_converts_string_from_db(self):
        """DB numeric columns sometimes surface as strings."""
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_scalar_result("99.99"))

        result = await repo.total_cost(_ACCOUNT_DB_ID, _START, _END)

        assert result == Decimal("99.99")

    @pytest.mark.asyncio
    async def test_returns_zero_when_coalesce_fires(self):
        """COALESCE(SUM(amount), 0) returns 0 on an empty table."""
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_scalar_result(0))

        result = await repo.total_cost(_ACCOUNT_DB_ID, _START, _END)

        assert result == Decimal("0")

    @pytest.mark.asyncio
    async def test_execute_called_exactly_once(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_scalar_result(Decimal("1")))

        await repo.total_cost(_ACCOUNT_DB_ID, _START, _END)

        assert session.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_large_value(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_scalar_result(Decimal("1234567.8901"))
        )
        result = await repo.total_cost(_ACCOUNT_DB_ID, _START, _END)
        assert result == Decimal("1234567.8901")


# ===========================================================================
# CostAnalyticsRepository.daily_trend
# ===========================================================================


class TestDailyTrend:
    @pytest.mark.asyncio
    async def test_empty_result(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        result = await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert result == []

    @pytest.mark.asyncio
    async def test_single_day(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(date(2026, 7, 1), Decimal("10.50"))])
        )

        result = await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert len(result) == 1
        row = result[0]
        assert row.usage_date == date(2026, 7, 1)
        assert row.total_amount == Decimal("10.50")

    @pytest.mark.asyncio
    async def test_returns_daily_trend_row_type(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(date(2026, 7, 1), Decimal("1"))])
        )

        result = await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0], DailyTrendRow)

    @pytest.mark.asyncio
    async def test_multiple_days_preserves_db_order(self):
        """The repository respects the order returned by the DB (ASC by date)."""
        raw_rows = [
            (date(2026, 7, 1), Decimal("10")),
            (date(2026, 7, 2), Decimal("20")),
            (date(2026, 7, 3), Decimal("30")),
        ]
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result(raw_rows))

        result = await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert [r.usage_date for r in result] == [
            date(2026, 7, 1),
            date(2026, 7, 2),
            date(2026, 7, 3),
        ]
        assert [r.total_amount for r in result] == [
            Decimal("10"),
            Decimal("20"),
            Decimal("30"),
        ]

    @pytest.mark.asyncio
    async def test_amount_converted_to_decimal(self):
        """DB may return numeric as int or float; must be cast to Decimal."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(date(2026, 7, 1), 42)])
        )

        result = await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0].total_amount, Decimal)
        assert result[0].total_amount == Decimal("42")

    @pytest.mark.asyncio
    async def test_execute_called_once(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert session.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_zero_amount_day(self):
        """A day with zero spend is included."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(date(2026, 7, 15), Decimal("0"))])
        )

        result = await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].total_amount == Decimal("0")


# ===========================================================================
# CostAnalyticsRepository.monthly_trend
# ===========================================================================


class TestMonthlyTrend:
    @pytest.mark.asyncio
    async def test_empty_result(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert result == []

    @pytest.mark.asyncio
    async def test_single_month(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(2026, 7, Decimal("500"))])
        )

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert len(result) == 1
        row = result[0]
        assert row.year == 2026
        assert row.month == 7
        assert row.total_amount == Decimal("500")

    @pytest.mark.asyncio
    async def test_returns_monthly_trend_row_type(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(2026, 7, Decimal("1"))])
        )

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0], MonthlyTrendRow)

    @pytest.mark.asyncio
    async def test_multiple_months_preserves_db_order(self):
        """Months are ordered chronologically (as requested in the SQL)."""
        raw_rows = [
            (2026, 5, Decimal("100")),
            (2026, 6, Decimal("200")),
            (2026, 7, Decimal("300")),
        ]
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result(raw_rows))

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert [(r.year, r.month) for r in result] == [
            (2026, 5), (2026, 6), (2026, 7)
        ]

    @pytest.mark.asyncio
    async def test_year_month_converted_to_int(self):
        """extract() may return floats (PostgreSQL: 2026.0); must cast to int."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(2026.0, 7.0, Decimal("200"))])
        )

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0].year, int)
        assert isinstance(result[0].month, int)
        assert result[0].year == 2026
        assert result[0].month == 7

    @pytest.mark.asyncio
    async def test_label_matches_year_month(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(2026, 9, Decimal("99"))])
        )

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].label == "2026-09"

    @pytest.mark.asyncio
    async def test_execute_called_once(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert session.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_amount_converted_to_decimal(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(2026, 7, 1000)])
        )

        result = await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0].total_amount, Decimal)


# ===========================================================================
# CostAnalyticsRepository.service_breakdown
# ===========================================================================


class TestServiceBreakdown:
    @pytest.mark.asyncio
    async def test_empty_result(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result == []

    @pytest.mark.asyncio
    async def test_single_service_hundred_percent(self):
        """One service in the window → 100 % share."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("Amazon EC2", Decimal("100"), Decimal("100"))])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert len(result) == 1
        assert result[0].name == "Amazon EC2"
        assert result[0].total_amount == Decimal("100")
        assert result[0].percentage == Decimal("100.00")

    @pytest.mark.asyncio
    async def test_two_services_correct_percentages(self):
        """80/20 split is represented correctly."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("Amazon EC2", Decimal("80"), Decimal("80.0000")),
                ("Amazon S3",  Decimal("20"), Decimal("20.0000")),
            ])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].percentage == Decimal("80.00")
        assert result[1].percentage == Decimal("20.00")

    @pytest.mark.asyncio
    async def test_zero_grand_total_percentage_is_zero(self):
        """When grand total is 0 the DB returns NULL pct; repository maps it to 0."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("Amazon EC2", Decimal("0"), None)])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].percentage == Decimal("0")

    @pytest.mark.asyncio
    async def test_percentage_rounded_to_two_decimal_places(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("Amazon EC2", Decimal("33.33"), Decimal("33.333333")),
            ])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].percentage == Decimal("33.33")

    @pytest.mark.asyncio
    async def test_returns_breakdown_row_type(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("Amazon EC2", Decimal("50"), Decimal("50"))])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0], BreakdownRow)

    @pytest.mark.asyncio
    async def test_ordered_descending_by_amount(self):
        """The DB returns rows ordered DESC; repository preserves that order."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("Amazon EC2",     Decimal("900"), Decimal("90")),
                ("Amazon S3",      Decimal("80"),  Decimal("8")),
                ("AWS Lambda",     Decimal("20"),  Decimal("2")),
            ])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        amounts = [r.total_amount for r in result]
        assert amounts == sorted(amounts, reverse=True)

    @pytest.mark.asyncio
    async def test_execute_called_once(self):
        """service_breakdown must not cause N+1 queries."""
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert session.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_amount_converted_to_decimal(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("Amazon EC2", 42, Decimal("100"))])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0].total_amount, Decimal)
        assert result[0].total_amount == Decimal("42")

    @pytest.mark.asyncio
    async def test_three_services_percentage_sum_correct(self):
        """Percentages from the DB (which accounts for the true grand total)
        should sum to ~100% when shown for all services."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("EC2",    Decimal("60"), Decimal("60")),
                ("S3",     Decimal("30"), Decimal("30")),
                ("Lambda", Decimal("10"), Decimal("10")),
            ])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END, limit=10)

        total_pct = sum(r.percentage for r in result)
        assert total_pct == Decimal("100.00")

    @pytest.mark.asyncio
    async def test_name_coerced_to_str(self):
        """Non-string group values are coerced to str."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([(None, Decimal("5"), Decimal("100"))])
        )

        result = await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0].name, str)


# ===========================================================================
# CostAnalyticsRepository.region_breakdown
# ===========================================================================


class TestRegionBreakdown:
    @pytest.mark.asyncio
    async def test_empty_result(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result == []

    @pytest.mark.asyncio
    async def test_single_region(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("us-east-1", Decimal("200"), Decimal("100"))])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert len(result) == 1
        assert result[0].name == "us-east-1"
        assert result[0].total_amount == Decimal("200")
        assert result[0].percentage == Decimal("100.00")

    @pytest.mark.asyncio
    async def test_returns_breakdown_row_type(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("us-east-1", Decimal("100"), Decimal("100"))])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert isinstance(result[0], BreakdownRow)

    @pytest.mark.asyncio
    async def test_two_regions_correct_percentages(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("us-east-1", Decimal("75"), Decimal("75.0000")),
                ("eu-west-1", Decimal("25"), Decimal("25.0000")),
            ])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].percentage == Decimal("75.00")
        assert result[1].percentage == Decimal("25.00")

    @pytest.mark.asyncio
    async def test_zero_grand_total_maps_to_zero_pct(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("us-east-1", Decimal("0"), None)])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].percentage == Decimal("0")

    @pytest.mark.asyncio
    async def test_execute_called_once(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert session.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_global_services_empty_string_region(self):
        """Global services (e.g. Route 53) appear with an empty-string region."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("",          Decimal("10"), Decimal("50.0000")),
                ("us-east-1", Decimal("10"), Decimal("50.0000")),
            ])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].name == ""
        assert result[1].name == "us-east-1"

    @pytest.mark.asyncio
    async def test_ordered_descending_by_amount(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([
                ("us-east-1", Decimal("500"), Decimal("50")),
                ("eu-west-1", Decimal("300"), Decimal("30")),
                ("ap-south-1", Decimal("200"), Decimal("20")),
            ])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        amounts = [r.total_amount for r in result]
        assert amounts == sorted(amounts, reverse=True)

    @pytest.mark.asyncio
    async def test_percentage_rounded_to_two_dp(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(
            return_value=_rows_result([("us-east-1", Decimal("1"), Decimal("33.3333333"))])
        )

        result = await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert result[0].percentage == Decimal("33.33")


# ===========================================================================
# Cross-method: default limit and custom limit
# ===========================================================================


class TestLimitParameter:
    @pytest.mark.asyncio
    async def test_service_breakdown_respects_custom_limit(self):
        """The limit parameter is passed to the SQL via the ORM — we verify
        the repository calls execute exactly once regardless of limit value."""
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END, limit=5)

        assert session.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_region_breakdown_respects_custom_limit(self):
        repo, session = _make_repo()
        session.execute = AsyncMock(return_value=_rows_result([]))

        await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END, limit=3)

        assert session.execute.await_count == 1


# ===========================================================================
# Cross-method: all five queries are independent (no shared state)
# ===========================================================================


class TestIndependentQueries:
    @pytest.mark.asyncio
    async def test_all_five_methods_call_execute_independently(self):
        """Each method should call execute exactly once; five calls total."""
        repo, session = _make_repo()
        session.execute = AsyncMock(
            side_effect=[
                _scalar_result(Decimal("100")),   # total_cost
                _rows_result([]),                  # daily_trend
                _rows_result([]),                  # monthly_trend
                _rows_result([]),                  # service_breakdown
                _rows_result([]),                  # region_breakdown
            ]
        )

        await repo.total_cost(_ACCOUNT_DB_ID, _START, _END)
        await repo.daily_trend(_ACCOUNT_DB_ID, _START, _END)
        await repo.monthly_trend(_ACCOUNT_DB_ID, _START, _END)
        await repo.service_breakdown(_ACCOUNT_DB_ID, _START, _END)
        await repo.region_breakdown(_ACCOUNT_DB_ID, _START, _END)

        assert session.execute.await_count == 5
