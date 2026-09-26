"""
Cost record repository.
"""

from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.cost_record import CostRecord
from app.models.enums import CostGranularity
from app.repositories.base import AsyncBaseRepository

logger = get_logger(__name__)


class CostRecordRepository(AsyncBaseRepository[CostRecord]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(CostRecord, session)

    # ------------------------------------------------------------------
    # Lookup by unique key
    # ------------------------------------------------------------------

    async def get_by_unique_key(
        self,
        aws_account_id: int,
        service_name: str,
        usage_date: date,
        region: str,
        granularity: CostGranularity,
    ) -> Optional[CostRecord]:
        """Return the record matching the unique constraint, or None."""
        stmt = select(CostRecord).where(
            CostRecord.aws_account_id == aws_account_id,
            CostRecord.service_name == service_name,
            CostRecord.usage_date == usage_date,
            CostRecord.region == region,
            CostRecord.granularity == granularity,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    # ------------------------------------------------------------------
    # List helpers
    # ------------------------------------------------------------------

    async def list_by_account_id(
        self,
        aws_account_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CostRecord]:
        """Return all cost records for a given AWS account (paginated)."""
        return await self.list(
            skip=skip,
            limit=limit,
            filters={"aws_account_id": aws_account_id},
        )

    async def list_by_date_range(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
        *,
        skip: int = 0,
        limit: int = 500,
    ) -> List[CostRecord]:
        """Return cost records for an account within an inclusive date range."""
        stmt = (
            select(CostRecord)
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .order_by(CostRecord.usage_date.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_all_by_date_range(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
    ) -> List[CostRecord]:
        """Return all DAILY cost records for an account within an inclusive date range."""
        stmt = (
            select(CostRecord)
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
                CostRecord.granularity == CostGranularity.DAILY,
            )
            .order_by(CostRecord.service_name, CostRecord.region, CostRecord.usage_date)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_by_region(
        self,
        aws_account_id: int,
        region: str,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[CostRecord]:
        """Return cost records for a specific region within an account."""
        stmt = (
            select(CostRecord)
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.region == region,
            )
            .order_by(CostRecord.usage_date.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Aggregation queries (used by CostAnalyticsService)
    # ------------------------------------------------------------------

    async def sum_by_account(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
        *,
        granularity: Optional[CostGranularity] = None,
    ) -> Decimal:
        """Return the total spend for an account over an inclusive date range."""
        stmt = select(func.coalesce(func.sum(CostRecord.amount), 0)).where(
            CostRecord.aws_account_id == aws_account_id,
            CostRecord.usage_date >= start_date,
            CostRecord.usage_date <= end_date,
        )
        if granularity is not None:
            stmt = stmt.where(CostRecord.granularity == granularity)
        result = await self.session.execute(stmt)
        return Decimal(str(result.scalar_one()))

    async def daily_totals(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
    ) -> List[Tuple[date, Decimal]]:
        """Return [(usage_date, total_amount)] ordered by date ascending.

        Only DAILY granularity rows are included so monthly rollups don't
        inflate per-day figures.
        """
        stmt = (
            select(
                CostRecord.usage_date,
                func.sum(CostRecord.amount).label("total"),
            )
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
                CostRecord.granularity == CostGranularity.DAILY,
            )
            .group_by(CostRecord.usage_date)
            .order_by(CostRecord.usage_date.asc())
        )
        result = await self.session.execute(stmt)
        return result.all()  # type: ignore[return-value]

    async def monthly_totals(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
    ) -> List[Tuple[int, int, Decimal]]:
        """Return [(year, month, total_amount)] ordered chronologically.

        Aggregates across all granularities so partial daily rows and monthly
        rollups land in the same calendar-month bucket.
        """
        year_col = extract("year", CostRecord.usage_date).label("year")
        month_col = extract("month", CostRecord.usage_date).label("month")

        stmt = (
            select(year_col, month_col, func.sum(CostRecord.amount).label("total"))
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .group_by(year_col, month_col)
            .order_by(year_col.asc(), month_col.asc())
        )
        result = await self.session.execute(stmt)
        return result.all()  # type: ignore[return-value]

    async def top_services(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
        *,
        limit: int = 10,
    ) -> List[Tuple[str, Decimal]]:
        """Return [(service_name, total_amount)] ordered by amount descending."""
        total_col = func.sum(CostRecord.amount).label("total")
        stmt = (
            select(CostRecord.service_name, total_col)
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .group_by(CostRecord.service_name)
            .order_by(total_col.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.all()  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Batch helpers (used by CostSyncService)
    # ------------------------------------------------------------------

    async def load_for_period(
        self,
        account_db_id: int,
        start_date: date,
        end_date: date,
        granularity: CostGranularity,
    ) -> Dict[Tuple[str, date, str], CostRecord]:
        """Load all existing records for one account + date range + granularity.

        Returns a dict keyed by ``(service_name, usage_date, region)`` for
        O(1) lookup during upsert partitioning.
        """
        stmt = select(CostRecord).where(
            CostRecord.aws_account_id == account_db_id,
            CostRecord.usage_date >= start_date,
            CostRecord.usage_date <= end_date,
            CostRecord.granularity == granularity,
        )
        result = await self.session.execute(stmt)
        return {(r.service_name, r.usage_date, r.region): r for r in result.scalars().all()}

    async def batch_upsert(
        self,
        rows: List[Dict],
        granularity: CostGranularity,
    ) -> Tuple[int, int, int]:
        """Batch-upsert cost records with in-memory partitioning.

        Algorithm
        ---------
        1. Identify the date range spanned by ``rows``.
        2. Load every existing record for that range in **one** SELECT.
        3. Partition ``rows`` into *new*, *changed*, and *unchanged* buckets.
        4. ``session.add_all()`` the new rows; mutate changed rows in-place
           (SQLAlchemy tracks dirty state automatically).
        5. ``session.flush()`` — the *caller* must commit.

        Args:
            rows:        List of dicts ready to hydrate a ``CostRecord``.
                         Every dict must contain the key ``"aws_account_id"``
                         (the integer FK).
            granularity: Used to scope the pre-load query.

        Returns:
            ``(imported, updated, skipped)`` counts.
        """
        if not rows:
            return 0, 0, 0

        account_db_id: int = rows[0]["aws_account_id"]
        dates = [r["usage_date"] for r in rows]
        start_date = min(dates)
        end_date = max(dates)

        existing_map = await self.load_for_period(
            account_db_id,
            start_date,
            end_date,
            granularity,
        )

        imported = 0
        updated = 0
        skipped = 0
        new_records: List[CostRecord] = []

        for row in rows:
            key = (row["service_name"], row["usage_date"], row["region"])
            existing = existing_map.get(key)

            if existing is None:
                new_records.append(CostRecord(**row))
                imported += 1
            elif existing.amount != row["amount"]:
                existing.amount = row["amount"]
                existing.currency = row["currency"]
                updated += 1
            else:
                skipped += 1

        if new_records:
            self.session.add_all(new_records)

        await self.session.flush()

        logger.info(
            "batch_upsert account_db_id=%d: imported=%d updated=%d skipped=%d",
            account_db_id,
            imported,
            updated,
            skipped,
        )
        return imported, updated, skipped

    async def top_regions(
        self,
        aws_account_id: int,
        start_date: date,
        end_date: date,
        *,
        limit: int = 10,
    ) -> List[Tuple[str, Decimal]]:
        """Return [(region, total_amount)] ordered by amount descending."""
        total_col = func.sum(CostRecord.amount).label("total")
        stmt = (
            select(CostRecord.region, total_col)
            .where(
                CostRecord.aws_account_id == aws_account_id,
                CostRecord.usage_date >= start_date,
                CostRecord.usage_date <= end_date,
            )
            .group_by(CostRecord.region)
            .order_by(total_col.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.all()  # type: ignore[return-value]
