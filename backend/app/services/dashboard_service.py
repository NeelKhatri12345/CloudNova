"""
DashboardService — assembles a cross-account cost dashboard from stored data.

Responsibilities
----------------
* Fetch all active AWS accounts owned by the authenticated user.
* For each account, run the analytics queries (daily totals, monthly totals,
  top services, top regions) via the shared repository layer.
* Merge per-account results into a single cross-account view:
    - daily_spend    → summed per calendar day
    - monthly_spend  → summed per calendar month
    - top_services   → summed per service name, ranked top-5
    - top_regions    → summed per region, ranked top-5
    - spend_trend    → daily totals enriched with 7-day rolling avg
    - month_over_month → computed from the merged monthly series
* Return a ``DashboardResponse`` with the merged metrics plus the list of
  connected accounts.

Non-goals
---------
* No AWS API calls.
* No AI / ML inference.
* No recommendations.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.cost_record_repository import CostRecordRepository
from app.schemas.cost_analytics import (
    MonthlySpendPoint,
    MonthOverMonth,
    RankedEntry,
    SpendDataPoint,
    TrendDataPoint,
)
from app.schemas.dashboard import ConnectedAccount, DashboardResponse

logger = get_logger(__name__)

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_TOP_N = 5
_ROLLING_WINDOW = 7  # days


class DashboardService:
    """Assemble a cross-account cost dashboard from stored CostRecord data."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.cost_repo = CostRecordRepository(session)

    # ==================================================================
    # Public entry point
    # ==================================================================

    async def get_dashboard(
        self,
        user_id: int,
        *,
        days: int = 30,
    ) -> DashboardResponse:
        """Build and return the full dashboard for the authenticated user.

        Args:
            user_id: ID of the authenticated user.
            days:    Trailing window in days (defaults to 30).

        Returns:
            ``DashboardResponse`` with all cost metrics merged across every
            active account that belongs to the user.
        """
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=days)

        # ------------------------------------------------------------------
        # 1. Fetch active accounts
        # ------------------------------------------------------------------
        accounts = await self.accounts_repo.list_by_user_id(user_id, active_only=True)

        connected = [
            ConnectedAccount.model_validate(a) for a in accounts
        ]

        logger.info(
            "[dashboard] user=%d accounts=%d window=%s→%s",
            user_id, len(accounts), start, end,
        )

        if not accounts:
            return self._empty_response(connected, start, end)

        # ------------------------------------------------------------------
        # 2. Gather per-account aggregated data (sequential; single DB session)
        # ------------------------------------------------------------------
        # Accumulators keyed by (date) or (year, month) or service/region name
        daily_acc: Dict[date, Decimal] = defaultdict(lambda: _ZERO)
        monthly_acc: Dict[Tuple[int, int], Decimal] = defaultdict(lambda: _ZERO)
        service_acc: Dict[str, Decimal] = defaultdict(lambda: _ZERO)
        region_acc: Dict[str, Decimal] = defaultdict(lambda: _ZERO)

        for account in accounts:
            db_id = account.id

            # Daily totals (DAILY granularity only)
            for row in await self.cost_repo.daily_totals(db_id, start, end):
                daily_acc[row[0]] += Decimal(str(row[1]))

            # Monthly totals (all granularities merged by calendar month)
            for row in await self.cost_repo.monthly_totals(db_id, start, end):
                monthly_acc[(int(row[0]), int(row[1]))] += Decimal(str(row[2]))

            # Top services — fetch more than _TOP_N so cross-account merge
            # can still produce accurate top-5 after re-ranking.
            for row in await self.cost_repo.top_services(
                db_id, start, end, limit=50
            ):
                service_acc[row[0]] += Decimal(str(row[1]))

            # Top regions
            for row in await self.cost_repo.top_regions(
                db_id, start, end, limit=50
            ):
                region_acc[row[0]] += Decimal(str(row[1]))

        # ------------------------------------------------------------------
        # 3. Compute total spend
        # ------------------------------------------------------------------
        total_spend = sum(monthly_acc.values(), _ZERO)

        # ------------------------------------------------------------------
        # 4. Build typed time-series
        # ------------------------------------------------------------------
        daily_spend = [
            SpendDataPoint(date=d, amount=amt)
            for d, amt in sorted(daily_acc.items())
        ]

        monthly_spend = [
            MonthlySpendPoint(year=yr, month=mo, amount=amt)
            for (yr, mo), amt in sorted(monthly_acc.items())
        ]

        # ------------------------------------------------------------------
        # 5. Build ranked lists
        # ------------------------------------------------------------------
        top_services = self._rank(service_acc, total_spend, limit=_TOP_N)
        top_regions = self._rank(region_acc, total_spend, limit=_TOP_N)

        # ------------------------------------------------------------------
        # 6. Build trend (daily series + rolling average)
        # ------------------------------------------------------------------
        spend_trend = self._build_trend(daily_acc)

        # ------------------------------------------------------------------
        # 7. Month-over-month
        # ------------------------------------------------------------------
        mom = self._build_mom(monthly_acc)

        logger.info(
            "[dashboard] user=%d total=%s daily_pts=%d monthly_pts=%d",
            user_id, total_spend, len(daily_spend), len(monthly_spend),
        )

        return DashboardResponse(
            generated_at=datetime.now(timezone.utc),
            window_start=start,
            window_end=end,
            currency="USD",
            connected_accounts=connected,
            account_count=len(connected),
            total_spend=total_spend,
            monthly_spend=monthly_spend,
            daily_spend=daily_spend,
            top_services=top_services,
            top_regions=top_regions,
            spend_trend=spend_trend,
            month_over_month=mom,
        )

    # ==================================================================
    # Internal builders
    # ==================================================================

    @staticmethod
    def _rank(
        acc: Dict[str, Decimal],
        total_spend: Decimal,
        *,
        limit: int,
    ) -> List[RankedEntry]:
        """Sort by amount descending, take top ``limit``, attach % share."""
        safe_total = total_spend if total_spend > _ZERO else Decimal("1")
        ranked = sorted(acc.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        return [
            RankedEntry(
                name=name,
                amount=amount,
                percentage=(amount / safe_total * _HUNDRED).quantize(Decimal("0.01")),
            )
            for name, amount in ranked
        ]

    @staticmethod
    def _build_trend(
        daily_acc: Dict[date, Decimal],
    ) -> List[TrendDataPoint]:
        """Produce daily trend points with a trailing 7-day rolling average."""
        points: List[Tuple[date, Decimal]] = sorted(daily_acc.items())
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
                TrendDataPoint(date=d, amount=amount, rolling_avg_7d=rolling_avg)
            )
        return trend

    @staticmethod
    def _build_mom(
        monthly_acc: Dict[Tuple[int, int], Decimal],
    ) -> Optional[MonthOverMonth]:
        """Compute MoM comparison between the last two months in the window."""
        months = sorted(monthly_acc.items())  # [(year, month), amount]
        if len(months) < 2:
            return None

        (prev_year, prev_month), prev_amount = months[-2]
        (curr_year, curr_month), curr_amount = months[-1]

        change_amount = curr_amount - prev_amount
        try:
            change_pct: Optional[Decimal] = (
                (change_amount / prev_amount * _HUNDRED).quantize(Decimal("0.01"))
                if prev_amount != _ZERO
                else None
            )
        except InvalidOperation:
            change_pct = None

        return MonthOverMonth(
            current_month_label=f"{curr_year:04d}-{curr_month:02d}",
            previous_month_label=f"{prev_year:04d}-{prev_month:02d}",
            current_amount=curr_amount,
            previous_amount=prev_amount,
            change_amount=change_amount,
            change_pct=change_pct,
        )

    @staticmethod
    def _empty_response(
        connected: List[ConnectedAccount],
        start: date,
        end: date,
    ) -> DashboardResponse:
        """Return a zero-spend dashboard when the user has no accounts."""
        return DashboardResponse(
            generated_at=datetime.now(timezone.utc),
            window_start=start,
            window_end=end,
            currency="USD",
            connected_accounts=connected,
            account_count=0,
            total_spend=_ZERO,
        )
