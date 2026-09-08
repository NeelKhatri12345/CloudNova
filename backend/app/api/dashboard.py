"""
Dashboard API endpoint.

GET /dashboard  — return a cross-account cost dashboard for the authenticated user.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.dashboard import DashboardResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_dashboard_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DashboardService:
    return DashboardService(session)


# ------------------------------------------------------------------
# GET /dashboard
# ------------------------------------------------------------------

@router.get(
    "",
    response_model=DashboardResponse,
    status_code=status.HTTP_200_OK,
    summary="User cost dashboard",
    description=(
        "Return a cross-account cost dashboard for the authenticated user. "
        "Cost metrics (daily spend, monthly spend, top services, top regions, "
        "spend trend, month-over-month) are aggregated across **all** active "
        "AWS accounts connected by the user. "
        "Only data already synced via POST /cost/sync is used — no live AWS calls."
    ),
)
async def get_dashboard(
    current_user: ActiveUserDep,
    service: Annotated[DashboardService, Depends(_get_dashboard_service)],
    days: Annotated[
        int,
        Query(
            ge=1,
            le=365,
            description=(
                "Trailing window in days for cost metrics. "
                "Defaults to 30 (last 30 days)."
            ),
        ),
    ] = 30,
) -> DashboardResponse:
    """
    Assemble and return the cost dashboard.

    The response includes:
    - **connected_accounts** — all active AWS accounts linked to the user.
    - **monthly_spend** — per-calendar-month totals across all accounts.
    - **daily_spend** — per-day totals (DAILY granularity records only).
    - **top_services** — top 5 AWS services by spend with % share.
    - **top_regions** — top 5 regions by spend with % share.
    - **spend_trend** — daily series enriched with a 7-day rolling average.
    - **month_over_month** — MoM Δ and % change between the last two months.
    """
    return await service.get_dashboard(
        user_id=current_user.id,
        days=days,
    )
