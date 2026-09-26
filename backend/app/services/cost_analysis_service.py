"""
CostAnalysisService — live Cost Explorer queries for the Cost Analysis API.

Responsibilities
----------------
* Verify that the requested AWS account belongs to the authenticated user.
* Build a :class:`CostExplorerService` using the account's AssumeRole config.
* Run blocking CE calls via :func:`run_blocking`.
* Map :exc:`AWSIntegrationError` to HTTP 502 (never return zero on failure).

Non-goals
---------
* Does NOT persist cost data.
* Does NOT expose HTTP endpoints directly.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Callable, List, TypeVar

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.integrations.aws.exceptions import AWSIntegrationError
from app.repositories.aws_account_repository import AWSAccountRepository
from app.schemas.cost_analytics import RankedEntry
from app.schemas.cost_api import DailyCostAnalysisResponse, ServiceCostAnalysisResponse
from app.schemas.cost_explorer import DateRange, Granularity, ServiceCostReport
from app.services.cost_explorer_service import CostExplorerService

logger = get_logger(__name__)

_T = TypeVar("_T")


class CostAnalysisService:
    """Fetch live cost data from AWS Cost Explorer for one connected account."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)

    async def get_daily_costs(
        self,
        user_id: int,
        account_id: int,
        start_date: date,
        end_date: date,
    ) -> DailyCostAnalysisResponse:
        """Return normalized daily service cost rows from Cost Explorer."""
        account = await self._resolve_account(user_id, account_id)
        ce_range = self._to_ce_date_range(start_date, end_date)

        report = await self._run_ce_for_account(
            account,
            lambda svc: svc.get_daily_service_cost(date_range=ce_range),
        )

        return DailyCostAnalysisResponse(
            aws_account_id=account.aws_account_id,
            start_date=start_date,
            end_date=end_date,
            currency=report.currency,
            total_cost=report.total.amount,
            records=list(report.records),
        )

    async def get_service_summary(
        self,
        user_id: int,
        account_id: int,
        start_date: date,
        end_date: date,
    ) -> ServiceCostAnalysisResponse:
        """Return service-level cost totals aggregated across the date window."""
        account = await self._resolve_account(user_id, account_id)
        ce_range = self._to_ce_date_range(start_date, end_date)

        report = await self._run_ce_for_account(
            account,
            lambda svc: svc.get_service_cost(
                date_range=ce_range,
                granularity=Granularity.DAILY,
            ),
        )

        return self._to_service_summary_response(
            aws_account_id=account.aws_account_id,
            start_date=start_date,
            end_date=end_date,
            report=report,
        )

    # ==================================================================
    # Internal helpers
    # ==================================================================

    async def _resolve_account(self, user_id: int, account_id: int):
        account = await self.accounts_repo.get_by_id_for_user(account_id, user_id)
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )
        return account

    @staticmethod
    def _to_ce_date_range(start_inclusive: date, end_inclusive: date) -> DateRange:
        """Convert API inclusive dates to CE's exclusive end convention."""
        return DateRange(
            start=start_inclusive,
            end=end_inclusive + timedelta(days=1),
        )

    @staticmethod
    def _build_cost_explorer_service(account) -> CostExplorerService:
        return CostExplorerService(
            aws_account_id=account.aws_account_id,
            role_arn=account.role_arn,
            role_session_name=f"CloudNova-CostAnalysis-{account.aws_account_id}",
        )

    async def _run_ce_for_account(
        self,
        account,
        fn: Callable[[CostExplorerService], _T],
    ) -> _T:
        def _call() -> _T:
            svc = self._build_cost_explorer_service(account)
            return fn(svc)

        try:
            return await run_blocking(_call)
        except AWSIntegrationError as exc:
            logger.error(
                "[cost-analysis] CE API error account=%s: %s",
                account.aws_account_id,
                exc,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Cost Explorer API error: {exc}",
            ) from exc

    @staticmethod
    def _to_service_summary_response(
        *,
        aws_account_id: str,
        start_date: date,
        end_date: date,
        report: ServiceCostReport,
    ) -> ServiceCostAnalysisResponse:
        total = report.total.amount
        services: List[RankedEntry] = []

        for service_name, cost in report.by_service.items():
            percentage = (
                (cost.amount / total * Decimal("100")).quantize(Decimal("0.01"))
                if total > 0
                else Decimal("0")
            )
            services.append(
                RankedEntry(
                    name=service_name,
                    amount=cost.amount,
                    currency=cost.unit,
                    percentage=percentage,
                )
            )

        services.sort(key=lambda entry: entry.amount, reverse=True)

        return ServiceCostAnalysisResponse(
            aws_account_id=aws_account_id,
            start_date=start_date,
            end_date=end_date,
            currency=report.currency,
            total_cost=total,
            services=services,
        )
