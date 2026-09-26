"""
CostAnalyticsRepository — read-only analytics queries over ``cost_records``.

Design
------
* All five query methods are scoped by ``(account_db_id, start_date, end_date)``.
* Return typed :class:`NamedTuple` row objects instead of raw DB tuples so
  callers have named-attribute access and IDE auto-complete.
* Does **not** inherit from ``AsyncBaseRepository`` — analytics queries are
  inherently different from CRUD: they aggregate, group, and rank rather than
  fetch individual rows.

SQL optimisations applied
--------------------------
``total_cost``
    ``COALESCE(SUM(amount), 0)`` avoids a ``None`` result on an empty table.

``daily_trend``
    Filters ``granularity = 'daily'`` so monthly rollup records do not inflate
    per-day figures.  Ordered ``ASC`` for time-series consumption.

``monthly_trend``
    Groups by ``(EXTRACT year, EXTRACT month)`` — cross-database compatible,
    avoids a ``date_trunc`` call that is PostgreSQL-specific.  Ordered
    chronologically.

``service_breakdown`` / ``region_breakdown``
    Use a *scalar subquery* for the grand total so the percentage is computed
    against the true window total (not just the top-N rows), even when
    ``limit`` excludes tail entries.  ``NULLIF(grand_total, 0)`` makes the
    division safe when no rows exist.  Percentages are rounded to two decimal
    places in Python after retrieval to keep the SQL simple and portable.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, NamedTuple

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.cost_record import CostRecord
from app.models.enums import CostGranularity

logger = get_logger(__name__)

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_PCT_PLACES = Decimal("0.01")


# ---------------------------------------------------------------------------
# Typed result rows
# ---------------------------------------------------------------------------


class DailyTrendRow(NamedTuple):
    """One day's aggregated cost."""

    usage_date: date
    total_amount: Decimal


class MonthlyTrendRow(NamedTuple):
    """One calendar-month's aggregated cost."""

    year: int
    month: int
    total_amount: Decimal

    @property
    def label(self) -> str:
        """Human-readable label, e.g. ``'2026-07'``."""
        return f"{self.year:04d}-{self.month:02d}"


class BreakdownRow(NamedTuple):
    """One service or region with its spend and share of the window total."""

    name: str
    total_amount: Decimal
    percentage: Decimal  # rounded to 2 dp; 0 when grand total is zero


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


class CostAnalyticsRepository:
    """Read-only analytics queries over the ``cost_records`` table.

    All methods accept the **integer** FK ``account_db_id`` — the database
    primary-key of the ``aws_accounts`` row, **not** the 12-digit AWS account
    ID string.  Date ranges are **inclusive** on both ends (``>=`` / ``<=``).

    Usage::

        repo = CostAnalyticsRepository(session)
        total = await repo.total_cost(account_db_id=42,
                                      start_date=date(2026, 7, 1),
                                      end_date=date(2026, 7, 31))
        services = await repo.service_breakdown(42, date(2026,7,1), date(2026,7,31))
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # 1. Total cost
    # ------------------------------------------------------------------

    async def total_cost(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
    ) -> Decimal:
        """Return the sum of all charges in the date window.

        Returns ``Decimal("0")`` when no matching rows exist
        (``COALESCE(SUM(amount), 0)`` guarantees a non-NULL result).

        Complexity: ``O(rows_in_window)`` — single aggregate scan.
        """
        stmt = select(func.coalesce(func.sum(CostRecord.amount), 0)).where(
            CostRecord.aws_account_id == account_db_id,
            CostRecord.usage_date >= start_date,
            CostRecord.usage_date <= end_date,
        )
        result = await self.session.execute(stmt)
        raw = result.scalar_one()
        value = Decimal(str(raw))
        logger.debug(
            "total_cost account_db_id=%d window=%s→%s → %s",
            account_db_id,
            start_date,
            end_date,
            value,
        )
        return value

    # ------------------------------------------------------------------
    # 2. Daily trend
    # ------------------------------------------------------------------

    async def daily_trend(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
    ) -> List[DailyTrendRow]:
        """Return per-day totals ordered chronologically (ascending).

        Only rows with ``granularity = DAILY`` are included so monthly
        rollup records do not inflate the per-day figures.

        Returns an empty list when no matching rows exist.

        Complexity: ``O(rows_in_window)`` — single aggregate scan with
        ``GROUP BY usage_date``.
        """
        total_col = func.sum(CostRecord.amount).label("total")
        stmt = (
            select(CostRecord.usage_date, total_col)
            .where(
                CostRecord.aws_account_id == account_db_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
                CostRecord.granularity == CostGranularity.DAILY,
            )
            .group_by(CostRecord.usage_date)
            .order_by(CostRecord.usage_date.asc())
        )
        result = await self.session.execute(stmt)
        rows = [
            DailyTrendRow(
                usage_date=row[0],
                total_amount=Decimal(str(row[1])),
            )
            for row in result.all()
        ]
        logger.debug(
            "daily_trend account_db_id=%d window=%s→%s → %d rows",
            account_db_id,
            start_date,
            end_date,
            len(rows),
        )
        return rows

    # ------------------------------------------------------------------
    # 3. Monthly trend
    # ------------------------------------------------------------------

    async def monthly_trend(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
    ) -> List[MonthlyTrendRow]:
        """Return per-calendar-month totals ordered chronologically.

        Aggregates across **all** granularities so daily rows and monthly
        rollup rows both land in the correct calendar-month bucket.

        Returns an empty list when no matching rows exist.

        Complexity: ``O(rows_in_window)`` — single aggregate scan with
        ``GROUP BY (year, month)``.
        """
        year_col = extract("year", CostRecord.usage_date).label("yr")
        month_col = extract("month", CostRecord.usage_date).label("mo")
        total_col = func.sum(CostRecord.amount).label("total")

        stmt = (
            select(year_col, month_col, total_col)
            .where(
                CostRecord.aws_account_id == account_db_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .group_by(year_col, month_col)
            .order_by(year_col.asc(), month_col.asc())
        )
        result = await self.session.execute(stmt)
        rows = [
            MonthlyTrendRow(
                year=int(row[0]),
                month=int(row[1]),
                total_amount=Decimal(str(row[2])),
            )
            for row in result.all()
        ]
        logger.debug(
            "monthly_trend account_db_id=%d window=%s→%s → %d months",
            account_db_id,
            start_date,
            end_date,
            len(rows),
        )
        return rows

    # ------------------------------------------------------------------
    # 4. Service breakdown
    # ------------------------------------------------------------------

    async def service_breakdown(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
        *,
        limit: int = 10,
    ) -> List[BreakdownRow]:
        """Return top-``limit`` AWS services by spend, with percentage share.

        The percentage is computed against the **true** grand total of the
        window (not just the top-N subset) via a scalar subquery so even when
        ``limit`` omits tail services the shares are meaningful.

        ``percentage`` is ``Decimal("0")`` when the grand total is zero
        (``NULLIF`` prevents a division-by-zero; the ``None`` result is
        normalised to ``0`` in Python).

        Returns an empty list when no matching rows exist.

        Complexity: ``O(rows_in_window)`` — two passes over the window
        (one for the scalar subquery, one for the main aggregation), both
        of which the PostgreSQL planner can satisfy with a single index scan.

        Args:
            limit: Maximum number of services to return.  Defaults to 10.
        """
        return await self._breakdown(
            account_db_id,
            start_date,
            end_date,
            group_col=CostRecord.service_name,
            limit=limit,
        )

    # ------------------------------------------------------------------
    # 5. Region breakdown
    # ------------------------------------------------------------------

    async def region_breakdown(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
        *,
        limit: int = 10,
    ) -> List[BreakdownRow]:
        """Return top-``limit`` AWS regions by spend, with percentage share.

        See :meth:`service_breakdown` for percentage semantics and SQL
        complexity notes — this method uses the same query template with
        ``region`` as the grouping column.

        Args:
            limit: Maximum number of regions to return.  Defaults to 10.
        """
        return await self._breakdown(
            account_db_id,
            start_date,
            end_date,
            group_col=CostRecord.region,
            limit=limit,
        )

    # ------------------------------------------------------------------
    # Internal shared breakdown query
    # ------------------------------------------------------------------

    async def _breakdown(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
        *,
        group_col,
        limit: int,
    ) -> List[BreakdownRow]:
        """Execute a grouped spend query with percentage share.

        The grand total is fetched via a scalar subquery so the DB evaluates
        it once per query execution.  ``NULLIF(grand_total, 0)`` makes the
        division safe; the Python post-processor maps ``None`` → ``Decimal("0")``.
        """
        # Scalar subquery — computed once, reused in the percentage expression.
        grand_total_sq = (
            select(func.coalesce(func.sum(CostRecord.amount), 0))
            .where(
                CostRecord.aws_account_id == account_db_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .scalar_subquery()
        )

        group_total = func.sum(CostRecord.amount).label("group_total")
        # NULLIF prevents division by zero; result is NULL when grand == 0
        pct_expr = (group_total / func.nullif(grand_total_sq, 0) * 100).label("pct")

        stmt = (
            select(group_col, group_total, pct_expr)
            .where(
                CostRecord.aws_account_id == account_db_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .group_by(group_col)
            .order_by(group_total.desc())
            .limit(limit)
        )

        result = await self.session.execute(stmt)
        rows = [
            BreakdownRow(
                name=str(row[0]),
                total_amount=Decimal(str(row[1])),
                percentage=(
                    Decimal(str(row[2])).quantize(_PCT_PLACES) if row[2] is not None else _ZERO
                ),
            )
            for row in result.all()
        ]
        logger.debug(
            "_breakdown group_col=%s account_db_id=%d window=%s→%s → %d rows",
            getattr(group_col, "key", group_col),
            account_db_id,
            start_date,
            end_date,
            len(rows),
        )
        return rows
