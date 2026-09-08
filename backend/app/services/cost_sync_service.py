"""
CostSyncService — orchestrates fetching Cost Explorer data and persisting
CostRecord rows with upsert semantics.

Responsibilities
----------------
* Verify that the requested AWS account belongs to the authenticated user.
* Delegate raw CE API calls to ``CostExplorerCollector`` (Milestone 3.1).
* Convert each ``DailyServiceRegionCostRecord`` DTO returned by the collector
  into a ``CostRecord`` DB row via the repository's ``batch_upsert`` helper.
* Run the full insert / update / skip logic inside **one database transaction**:
  the session is only committed after all rows are flushed successfully.
* Return a ``CostSyncResponse`` summary (imported / updated / skipped).
* Emit structured log entries at INFO (start, finish) and WARNING (errors).

Non-goals
---------
* Does NOT expose HTTP endpoints.
* Does NOT perform any IAM / account validation beyond ownership checks.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Tuple

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSIntegrationError,
    AWSSessionConfig,
    AWSSessionManager,
)
from app.integrations.aws.collectors.cost_explorer import CostExplorerCollector
from app.models.enums import CostGranularity
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.cost_record_repository import CostRecordRepository
from app.schemas.cost_explorer import CostMetric
from app.schemas.cost_sync import CostSyncRequest, CostSyncResponse

logger = get_logger(__name__)

# Records sent to the DB in one add_all() call.  Keeps memory bounded for
# very large syncs (e.g. 365 days × 100 services × 20 regions ≈ 730 k rows).
_BATCH_SIZE = 500


class CostSyncService:
    """Fetch CE cost data and persist it into ``cost_records`` with upsert logic.

    All DB writes are flushed inside a single transaction that is committed
    exactly once at the end of a successful :meth:`sync` call.  If anything
    fails the session is left uncommitted so the caller / middleware can roll it
    back.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.cost_repo = CostRecordRepository(session)
        self._session_manager = AWSSessionManager()
        self._client_factory = AWSClientFactory(self._session_manager)

    # ==================================================================
    # Public entry point
    # ==================================================================

    async def sync(
        self,
        user_id: int,
        request: CostSyncRequest,
    ) -> CostSyncResponse:
        """Run the full cost-sync flow for one AWS account.

        Args:
            user_id:  ID of the authenticated user (ownership guard).
            request:  Validated request body from the API layer.

        Returns:
            :class:`~app.schemas.cost_sync.CostSyncResponse` with tallies.

        Raises:
            HTTPException 404:  If the account is not found or inactive.
            HTTPException 502:  If the AWS Cost Explorer call fails.
        """
        # ------------------------------------------------------------------
        # 1. Resolve & verify the account
        # ------------------------------------------------------------------
        account = await self.accounts_repo.get_by_id_for_user(
            request.account_id, user_id
        )
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )

        logger.info(
            "[cost-sync] start account=%s (db_id=%d) days=%d metric=%s",
            account.aws_account_id,
            account.id,
            request.days,
            request.metric.value,
        )

        # ------------------------------------------------------------------
        # 2. Build date range
        # ------------------------------------------------------------------
        start_date, end_date = self._build_date_range(request.days)

        logger.info(
            "[cost-sync] date_range start=%s end=%s (exclusive)",
            start_date,
            end_date,
        )

        # ------------------------------------------------------------------
        # 3. Collect via CostExplorerCollector
        # ------------------------------------------------------------------
        report = await run_blocking(
            self._collect,
            account,
            start_date,
            end_date,
            request.metric,
        )

        logger.info(
            "[cost-sync] collector returned %d records for account=%s",
            len(report.records),
            account.aws_account_id,
        )

        # ------------------------------------------------------------------
        # 4. Convert DTOs → row dicts
        # ------------------------------------------------------------------
        rows = [
            self._record_to_row(account.id, rec)
            for rec in report.records
        ]

        # ------------------------------------------------------------------
        # 5. Batch upsert inside a single transaction
        # ------------------------------------------------------------------
        imported, updated, skipped = await self._persist_all(rows)

        # ------------------------------------------------------------------
        # 6. Commit — one round-trip for the entire sync
        # ------------------------------------------------------------------
        await self.session.commit()

        # ------------------------------------------------------------------
        # 7. Log summary and return
        # ------------------------------------------------------------------
        synced_at = datetime.now(timezone.utc)
        logger.info(
            "[cost-sync] done account=%s | total=%d imported=%d "
            "updated=%d skipped=%d",
            account.aws_account_id,
            len(rows),
            imported,
            updated,
            skipped,
        )

        return CostSyncResponse(
            aws_account_id=account.aws_account_id,
            synced_at=synced_at,
            granularity=request.granularity,
            metric=request.metric,
            imported=imported,
            updated=updated,
            skipped=skipped,
            total_fetched=len(rows),
            errors=[],
        )

    # ==================================================================
    # Internal: collection
    # ==================================================================

    def _collect(self, account, start_date: date, end_date: date, metric: CostMetric):
        """Build a :class:`CostExplorerCollector` and call ``collect``.

        Extracted for testability (callers can mock ``_collect``).

        Raises:
            HTTPException 502: wraps any :exc:`AWSIntegrationError`.
        """
        assume_cfg = AWSAssumeRoleConfig(
            role_arn=account.role_arn,
            role_session_name=f"CloudNova-CostSync-{account.aws_account_id}",
        )
        session_cfg = AWSSessionConfig(region_name="us-east-1")
        collector = CostExplorerCollector(
            self._client_factory,
            assume_role_config=assume_cfg,
            session_config=session_cfg,
        )

        try:
            return collector.collect(
                account.aws_account_id,
                start_date,
                end_date,
                metric=metric,
            )
        except AWSIntegrationError as exc:
            logger.error(
                "[cost-sync] CE API error account=%s: %s",
                account.aws_account_id,
                exc,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Cost Explorer API error: {exc}",
            ) from exc

    # ==================================================================
    # Internal: persistence
    # ==================================================================

    @staticmethod
    def _record_to_row(account_db_id: int, rec) -> dict:
        """Convert a :class:`DailyServiceRegionCostRecord` DTO to a row dict."""
        return {
            "aws_account_id": account_db_id,
            "service_name": rec.service,
            "usage_date": rec.usage_date,
            "region": rec.region,
            "amount": rec.amount,
            "currency": rec.currency,
            "granularity": CostGranularity.DAILY,
        }

    async def _persist_all(
        self,
        rows: List[dict],
    ) -> Tuple[int, int, int]:
        """Persist all rows via the repository's batch-upsert helper.

        Large payloads are split into chunks of :attr:`_BATCH_SIZE` so the
        in-memory partition step stays bounded.  Each chunk shares the same
        session and is flushed before moving to the next; the *caller* commits.

        Returns:
            ``(imported, updated, skipped)`` cumulative across all chunks.
        """
        if not rows:
            logger.info("[cost-sync] no rows to persist — nothing to do")
            return 0, 0, 0

        total_imported = total_updated = total_skipped = 0
        n_chunks = math.ceil(len(rows) / _BATCH_SIZE)

        for chunk_idx in range(n_chunks):
            chunk = rows[chunk_idx * _BATCH_SIZE : (chunk_idx + 1) * _BATCH_SIZE]
            imported, updated, skipped = await self.cost_repo.batch_upsert(
                chunk,
                CostGranularity.DAILY,
            )
            total_imported += imported
            total_updated += updated
            total_skipped += skipped

            logger.debug(
                "[cost-sync] chunk %d/%d: imported=%d updated=%d skipped=%d",
                chunk_idx + 1,
                n_chunks,
                imported,
                updated,
                skipped,
            )

        return total_imported, total_updated, total_skipped

    # ==================================================================
    # Internal: date range helpers
    # ==================================================================

    @staticmethod
    def _build_date_range(days: int) -> Tuple[date, date]:
        """Return ``(start_date, end_date)`` for the last *days* calendar days.

        ``end_date`` is *today* (exclusive, following the CE convention).
        ``start_date`` is ``today - days``.
        """
        today = datetime.now(timezone.utc).date()
        start = today - timedelta(days=days)
        end = today  # CE end is exclusive
        return start, end
