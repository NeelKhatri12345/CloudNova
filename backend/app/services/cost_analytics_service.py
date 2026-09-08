"""
CostAnalyticsService — compute cost analytics from stored CostRecord data.

All computations use the database only (no AWS API calls).

Metrics computed
----------------
* total_spend        – SUM of all charges in the requested window.
* daily_spend        – Per-day totals (DAILY granularity rows).
* monthly_spend      – Per-calendar-month totals (all granularities).
* top_services       – Top-N AWS services by spend, with % share.
* top_regions        – Top-N regions by spend, with % share.
* spend_trend        – Daily spend series enriched with a 7-day rolling avg.
* month_over_month   – MoM Δ and % change between the last two calendar months.

Non-goals
---------
* No AWS API calls.
* No AI / ML inference.
* No HTTP exposure (that is the API layer's responsibility).
"""
from __future__ import annotations

import calendar
from collections import deque
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.cost_record_repository import CostRecordRepository
from app.schemas.cost_analytics import (
    CostAnalyticsRequest,
    CostAnalyticsResponse,
    MonthlySpendPoint,
    MonthOverMonth,
    RankedEntry,
    SpendDataPoint,
    TrendDataPoint,
)

logger = get_logger(__name__)

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_ROLLING_WINDOW = 7  # days for rolling average


class CostAnalyticsService:
    """Read-only analytics over persisted CostRecord rows."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.cost_repo = CostRecordRepository(session)

    # ==================================================================
    # Public entry point
    # ==================================================================

    async def get_analytics(
        self,
        user_id: int,
        request: CostAnalyticsRequest,
    ) -> CostAnalyticsResponse:
        """Return a full analytics report for one account and date window.

        Args:
            user_id:  Authenticated user's DB ID (ownership guard).
            request:  Validated request params from the API layer.

        Returns:
            ``CostAnalyticsResponse`` populated with all seven metrics.

        Raises:
            HTTPException 400: If start_date >= end_date.
            HTTPException 404: If the account is not found / inactive.
        """
        # ------------------------------------------------------------------
        # 1. Validate date window
        # ------------------------------------------------------------------
        if request.start_date >= request.end_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="start_date must be strictly before end_date.",
            )

        # ------------------------------------------------------------------
        # 2. Verify account ownership
        # ------------------------------------------------------------------
        account = await self.accounts_repo.get_by_id_for_user(
            request.account_id, user_id
        )
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )

        start = request.start_date
        end = request.end_date
        account_db_id = account.id
        aws_account_id = account.aws_account_id

        logger.info(
            "[analytics] account=%s window=%s→%s top_n=%d",
            aws_account_id, start, end, request.top_n,
        )

        # ------------------------------------------------------------------
        # 3. Run all DB queries concurrently (in separate awaits — same
        #    async session cannot be used truly in parallel, but grouping
        #    the calls makes the intent clear and allows easy conversion to
        #    asyncio.gather with separate sessions if needed).
        # ------------------------------------------------------------------
        total_spend = await self.cost_repo.sum_by_account(
            account_db_id, start, end
        )
        raw_daily = await self.cost_repo.daily_totals(account_db_id, start, end)
        raw_monthly = await self.cost_repo.monthly_totals(account_db_id, start, end)
        raw_services = await self.cost_repo.top_services(
            account_db_id, start, end, limit=request.top_n
        )
        raw_regions = await self.cost_repo.top_regions(
            account_db_id, start, end, limit=request.top_n
        )

        # ------------------------------------------------------------------
        # 4. Build each metric from raw query results
        # ------------------------------------------------------------------
        daily_spend = self._build_daily_spend(raw_daily)
        monthly_spend = self._build_monthly_spend(raw_monthly)
        top_services = self._build_ranked_entries(raw_services, total_spend)
        top_regions = self._build_ranked_entries(raw_regions, total_spend)
        spend_trend = self._build_spend_trend(raw_daily)
        mom = self._build_month_over_month(raw_monthly)

        logger.info(
            "[analytics] account=%s total=%s daily_pts=%d monthly_pts=%d "
            "services=%d regions=%d",
            aws_account_id,
            total_spend,
            len(daily_spend),
            len(monthly_spend),
            len(top_services),
            len(top_regions),
        )

        return CostAnalyticsResponse(
            aws_account_id=aws_account_id,
            start_date=start,
            end_date=end,
            currency="USD",
            total_spend=total_spend,
            daily_spend=daily_spend,
            monthly_spend=monthly_spend,
            top_services=top_services,
            top_regions=top_regions,
            spend_trend=spend_trend,
            month_over_month=mom,
        )

    # ==================================================================
    # Internal builders
    # ==================================================================

    @staticmethod
    def _build_daily_spend(
        raw: list,
    ) -> List[SpendDataPoint]:
        """Map daily_totals query rows → list of SpendDataPoint."""
        return [
            SpendDataPoint(
                date=row[0],
                amount=Decimal(str(row[1])),
            )
            for row in raw
        ]

    @staticmethod
    def _build_monthly_spend(
        raw: list,
    ) -> List[MonthlySpendPoint]:
        """Map monthly_totals query rows → list of MonthlySpendPoint."""
        return [
            MonthlySpendPoint(
                year=int(row[0]),
                month=int(row[1]),
                amount=Decimal(str(row[2])),
            )
            for row in raw
        ]

    @staticmethod
    def _build_ranked_entries(
        raw: list,
        total_spend: Decimal,
    ) -> List[RankedEntry]:
        """Build a ranked list with percentage-of-total share.

        Args:
            raw:         Rows of (name, amount) from the DB query.
            total_spend: Window total used to compute percentage share.
        """
        entries: List[RankedEntry] = []
        safe_total = total_spend if total_spend > _ZERO else Decimal("1")

        for row in raw:
            name = row[0]
            amount = Decimal(str(row[1]))
            pct = (amount / safe_total * _HUNDRED).quantize(Decimal("0.01"))
            entries.append(
                RankedEntry(name=name, amount=amount, percentage=pct)
            )
        return entries

    @staticmethod
    def _build_spend_trend(
        raw: list,
    ) -> List[TrendDataPoint]:
        """Enrich daily spend with a centred 7-day rolling average.

        The rolling average uses a trailing window (days [i-6 .. i]) so the
        most recent day always has a value as long as ≥ 7 data points exist.
        Points before the 7th are emitted with ``rolling_avg_7d=None``.
        """
        points: List[Tuple[date, Decimal]] = [
            (row[0], Decimal(str(row[1]))) for row in raw
        ]

        window: deque[Decimal] = deque(maxlen=_ROLLING_WINDOW)
        trend: List[TrendDataPoint] = []

        for idx, (d, amount) in enumerate(points):
            window.append(amount)
            rolling_avg: Optional[Decimal] = None
            if idx >= _ROLLING_WINDOW - 1:
                rolling_avg = (sum(window) / _ROLLING_WINDOW).quantize(  # type: ignore[arg-type]
                    Decimal("0.0001")
                )
            trend.append(
                TrendDataPoint(
                    date=d,
                    amount=amount,
                    rolling_avg_7d=rolling_avg,
                )
            )

        return trend

    @staticmethod
    def _build_month_over_month(
        raw: list,
    ) -> Optional[MonthOverMonth]:
        """Compute MoM comparison between the last two calendar months.

        Returns ``None`` when fewer than two months of data exist in the window.
        """
        monthly: List[Tuple[int, int, Decimal]] = [
            (int(row[0]), int(row[1]), Decimal(str(row[2]))) for row in raw
        ]

        if len(monthly) < 2:
            return None

        # Use the two most recent months
        prev_year, prev_month, prev_amount = monthly[-2]
        curr_year, curr_month, curr_amount = monthly[-1]

        change_amount = curr_amount - prev_amount

        try:
            change_pct: Optional[Decimal] = (
                (change_amount / prev_amount * _HUNDRED).quantize(Decimal("0.01"))
                if prev_amount != _ZERO
                else None
            )
        except InvalidOperation:
            change_pct = None

        def _label(year: int, month: int) -> str:
            return f"{year:04d}-{month:02d}"

        return MonthOverMonth(
            current_month_label=_label(curr_year, curr_month),
            previous_month_label=_label(prev_year, prev_month),
            current_amount=curr_amount,
            previous_amount=prev_amount,
            change_amount=change_amount,
            change_pct=change_pct,
        )
