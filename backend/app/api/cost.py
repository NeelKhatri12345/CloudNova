"""
Cost API endpoints.

POST /cost/sync      — sync Cost Explorer data for one account, return summary.
GET  /cost/summary   — total spend + daily + monthly time-series.
GET  /cost/services  — top services by spend with % share.
GET  /cost/regions   — top regions by spend with % share.
GET  /cost/trend     — daily spend series with 7-day rolling average + MoM.
GET  /cost/analysis/daily    — live daily service costs from Cost Explorer.
GET  /cost/analysis/services — live service-level cost summary from Cost Explorer.
GET  /cost/correlation       — inventory ↔ CE cost correlation for one account.

Input validation
----------------
* ``account_id``  : required integer ≥ 1 on all GET endpoints.
* ``start_date``  : optional ISO date; defaults to 30 days ago.
* ``end_date``    : optional ISO date; defaults to today.
* Date ordering   : ``start_date`` must be strictly before ``end_date``.
  Violation raises HTTP 422 at the route layer (before the service layer).
* ``top_n``       : optional 1–50 integer for service/region endpoints.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.cost_analytics import CostAnalyticsRequest
from app.schemas.cost_api import (
    CostRegionsResponse,
    CostServicesResponse,
    CostSummaryResponse,
    CostTrendResponse,
    DailyCostAnalysisResponse,
    ServiceCostAnalysisResponse,
)
from app.schemas.cost_correlation import CostCorrelationResponse
from app.schemas.cost_sync import CostSyncRequest, CostSyncResponse
from app.services.cost_analysis_service import CostAnalysisService
from app.services.cost_analytics_service import CostAnalyticsService
from app.services.cost_correlation_service import CostCorrelationService
from app.services.cost_sync_service import CostSyncService

router = APIRouter(
    prefix="/cost",
    tags=["Costs"],
    dependencies=[Depends(get_current_active_user)],
)


# ---------------------------------------------------------------------------
# Dependency factories
# ---------------------------------------------------------------------------


async def _get_cost_sync_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CostSyncService:
    return CostSyncService(session)


async def _get_analytics_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CostAnalyticsService:
    return CostAnalyticsService(session)


async def _get_cost_analysis_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CostAnalysisService:
    return CostAnalysisService(session)


async def _get_cost_correlation_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CostCorrelationService:
    return CostCorrelationService(session)


# ---------------------------------------------------------------------------
# Validated date-range dependency
# ---------------------------------------------------------------------------


def _default_start() -> date:
    return datetime.now(timezone.utc).date() - timedelta(days=30)


def _default_end() -> date:
    return datetime.now(timezone.utc).date()


async def _date_range(
    start_date: Annotated[
        Optional[date],
        Query(
            description=(
                "Inclusive start date (YYYY-MM-DD). "
                "Defaults to 30 days before today."
            ),
        ),
    ] = None,
    end_date: Annotated[
        Optional[date],
        Query(
            description=(
                "Inclusive end date (YYYY-MM-DD). "
                "Defaults to today."
            ),
        ),
    ] = None,
) -> Tuple[date, date]:
    """Resolve optional date params and enforce ``start < end``.

    Raises:
        HTTPException 422: If ``start_date >= end_date`` after defaults
                           are applied.
    """
    start = start_date or _default_start()
    end = end_date or _default_end()

    if start >= end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"start_date ({start}) must be strictly before "
                f"end_date ({end})."
            ),
        )
    return start, end


DateRangeDep = Annotated[Tuple[date, date], Depends(_date_range)]


# ---------------------------------------------------------------------------
# POST /costs/sync
# ---------------------------------------------------------------------------


@router.post(
    "/sync",
    response_model=CostSyncResponse,
    status_code=status.HTTP_200_OK,
    summary="Sync cost data from AWS Cost Explorer",
    description=(
        "Fetch daily cost records from AWS Cost Explorer for the specified "
        "account and persist them in the database with upsert semantics.\n\n"
        "* **imported** — new ``CostRecord`` rows created.\n"
        "* **updated**  — existing rows whose amount changed.\n"
        "* **skipped**  — rows with an identical amount already stored.\n\n"
        "The entire batch is committed in a single database transaction."
    ),
)
async def sync_cost(
    body: CostSyncRequest,
    current_user: ActiveUserDep,
    service: Annotated[CostSyncService, Depends(_get_cost_sync_service)],
) -> CostSyncResponse:
    """Trigger a foreground cost sync for one AWS account."""
    return await service.sync(user_id=current_user.id, request=body)


# ---------------------------------------------------------------------------
# GET /costs/summary
# ---------------------------------------------------------------------------


@router.get(
    "/summary",
    response_model=CostSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Cost summary",
    description=(
        "Return total spend, daily spend time-series, and monthly spend "
        "time-series for the given account and date window.\n\n"
        "Only data already synced to the local database is returned — "
        "call **POST /costs/sync** first if you need fresh AWS data."
    ),
)
async def get_cost_summary(
    current_user: ActiveUserDep,
    service: Annotated[CostAnalyticsService, Depends(_get_analytics_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
) -> CostSummaryResponse:
    start, end = date_range
    report = await service.get_analytics(
        user_id=current_user.id,
        request=CostAnalyticsRequest(account_id=account_id, start_date=start, end_date=end),
    )
    return CostSummaryResponse(
        aws_account_id=report.aws_account_id,
        start_date=report.start_date,
        end_date=report.end_date,
        currency=report.currency,
        total_spend=report.total_spend,
        daily_spend=report.daily_spend,
        monthly_spend=report.monthly_spend,
    )


# ---------------------------------------------------------------------------
# GET /costs/trend
# ---------------------------------------------------------------------------


@router.get(
    "/trend",
    response_model=CostTrendResponse,
    status_code=status.HTTP_200_OK,
    summary="Spend trend with month-over-month comparison",
    description=(
        "Return the daily spend series (with 7-day rolling average) and a "
        "month-over-month comparison for the last two calendar months in the "
        "window.\n\n"
        "``month_over_month`` is ``null`` when fewer than two calendar months "
        "of data exist in the window."
    ),
)
async def get_cost_trend(
    current_user: ActiveUserDep,
    service: Annotated[CostAnalyticsService, Depends(_get_analytics_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
) -> CostTrendResponse:
    start, end = date_range
    report = await service.get_analytics(
        user_id=current_user.id,
        request=CostAnalyticsRequest(account_id=account_id, start_date=start, end_date=end),
    )
    return CostTrendResponse(
        aws_account_id=report.aws_account_id,
        start_date=report.start_date,
        end_date=report.end_date,
        currency=report.currency,
        spend_trend=report.spend_trend,
        month_over_month=report.month_over_month,
    )


# ---------------------------------------------------------------------------
# GET /costs/services
# ---------------------------------------------------------------------------


@router.get(
    "/services",
    response_model=CostServicesResponse,
    status_code=status.HTTP_200_OK,
    summary="Top services by cost",
    description=(
        "Return the top-N AWS services ranked by total spend over the "
        "requested window, with each service's percentage share of the "
        "window total."
    ),
)
async def get_cost_services(
    current_user: ActiveUserDep,
    service: Annotated[CostAnalyticsService, Depends(_get_analytics_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
    top_n: Annotated[
        int,
        Query(ge=1, le=50, description="Maximum number of services to return (1–50)."),
    ] = 10,
) -> CostServicesResponse:
    start, end = date_range
    report = await service.get_analytics(
        user_id=current_user.id,
        request=CostAnalyticsRequest(
            account_id=account_id,
            start_date=start,
            end_date=end,
            top_n=top_n,
        ),
    )
    return CostServicesResponse(
        aws_account_id=report.aws_account_id,
        start_date=report.start_date,
        end_date=report.end_date,
        currency=report.currency,
        total_spend=report.total_spend,
        top_services=report.top_services,
    )


# ---------------------------------------------------------------------------
# GET /costs/regions
# ---------------------------------------------------------------------------


@router.get(
    "/regions",
    response_model=CostRegionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Top regions by cost",
    description=(
        "Return the top-N AWS regions ranked by total spend over the "
        "requested window, with each region's percentage share of the "
        "window total."
    ),
)
async def get_cost_regions(
    current_user: ActiveUserDep,
    service: Annotated[CostAnalyticsService, Depends(_get_analytics_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
    top_n: Annotated[
        int,
        Query(ge=1, le=50, description="Maximum number of regions to return (1–50)."),
    ] = 10,
) -> CostRegionsResponse:
    start, end = date_range
    report = await service.get_analytics(
        user_id=current_user.id,
        request=CostAnalyticsRequest(
            account_id=account_id,
            start_date=start,
            end_date=end,
            top_n=top_n,
        ),
    )
    return CostRegionsResponse(
        aws_account_id=report.aws_account_id,
        start_date=report.start_date,
        end_date=report.end_date,
        currency=report.currency,
        total_spend=report.total_spend,
        top_regions=report.top_regions,
    )


# ---------------------------------------------------------------------------
# GET /cost/analysis/daily — live Cost Explorer
# ---------------------------------------------------------------------------


@router.get(
    "/analysis/daily",
    response_model=DailyCostAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Live daily service costs",
    description=(
        "Return normalized daily cost records grouped by AWS service, "
        "fetched live from AWS Cost Explorer via the connected account's "
        "AssumeRole credentials.\n\n"
        "Unlike **GET /cost/summary**, this endpoint does not read from the "
        "local database."
    ),
)
async def get_cost_analysis_daily(
    current_user: ActiveUserDep,
    service: Annotated[CostAnalysisService, Depends(_get_cost_analysis_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
) -> DailyCostAnalysisResponse:
    start, end = date_range
    return await service.get_daily_costs(
        user_id=current_user.id,
        account_id=account_id,
        start_date=start,
        end_date=end,
    )


# ---------------------------------------------------------------------------
# GET /cost/analysis/services — live Cost Explorer
# ---------------------------------------------------------------------------


@router.get(
    "/analysis/services",
    response_model=ServiceCostAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Live service-level cost summary",
    description=(
        "Return AWS service costs aggregated over the requested window, "
        "fetched live from AWS Cost Explorer.\n\n"
        "Each service includes its total spend and percentage share of the "
        "window total."
    ),
)
async def get_cost_analysis_services(
    current_user: ActiveUserDep,
    service: Annotated[CostAnalysisService, Depends(_get_cost_analysis_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
) -> ServiceCostAnalysisResponse:
    start, end = date_range
    return await service.get_service_summary(
        user_id=current_user.id,
        account_id=account_id,
        start_date=start,
        end_date=end,
    )


# ---------------------------------------------------------------------------
# GET /cost/correlation — inventory ↔ CE cost correlation
# ---------------------------------------------------------------------------


@router.get(
    "/correlation",
    response_model=CostCorrelationResponse,
    status_code=status.HTTP_200_OK,
    summary="Correlate inventory resources with cost data",
    description=(
        "Join synced Cost Explorer service+region cost pools with discovered "
        "inventory resources for one account.\n\n"
        "Cost is **allocated** equally among billable resources in a matching "
        "service+region bucket — this is not resource-level CE billing unless "
        "AWS exposes that dimension.\n\n"
        "Resources without matching cost return ``cost: null``.  Unmatched "
        "cost pools and resources are listed separately."
    ),
)
async def get_cost_correlation(
    current_user: ActiveUserDep,
    service: Annotated[CostCorrelationService, Depends(_get_cost_correlation_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    date_range: DateRangeDep,
) -> CostCorrelationResponse:
    start, end = date_range
    return await service.get_correlation(
        user_id=current_user.id,
        account_id=account_id,
        start_date=start,
        end_date=end,
    )
