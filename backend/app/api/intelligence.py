"""
Resource intelligence API.

GET /intelligence/resources — unified inventory + cost + metrics view.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.resource_intelligence import ResourceIntelligenceResponse
from app.services.resource_intelligence_service import ResourceIntelligenceService

router = APIRouter(
    prefix="/intelligence",
    tags=["Intelligence"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_intelligence_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ResourceIntelligenceService:
    return ResourceIntelligenceService(session)


def _default_cost_start() -> date:
    return datetime.now(timezone.utc).date() - timedelta(days=30)


def _default_cost_end() -> date:
    return datetime.now(timezone.utc).date()


async def _cost_date_range(
    start_date: Annotated[
        Optional[date],
        Query(description="Inclusive cost window start (YYYY-MM-DD). Defaults to 30 days ago."),
    ] = None,
    end_date: Annotated[
        Optional[date],
        Query(description="Inclusive cost window end (YYYY-MM-DD). Defaults to today."),
    ] = None,
) -> Tuple[date, date]:
    start = start_date or _default_cost_start()
    end = end_date or _default_cost_end()
    if start >= end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"start_date ({start}) must be strictly before end_date ({end}).",
        )
    return start, end


def _default_metrics_start() -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=7)


def _default_metrics_end() -> datetime:
    return datetime.now(timezone.utc)


async def _metrics_time_range(
    metrics_start_time: Annotated[
        Optional[datetime],
        Query(description="Inclusive UTC metrics start (ISO-8601). Defaults to 7 days ago."),
    ] = None,
    metrics_end_time: Annotated[
        Optional[datetime],
        Query(description="Exclusive UTC metrics end (ISO-8601). Defaults to now."),
    ] = None,
) -> Tuple[datetime, datetime]:
    start = metrics_start_time or _default_metrics_start()
    end = metrics_end_time or _default_metrics_end()

    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    else:
        start = start.astimezone(timezone.utc)

    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    else:
        end = end.astimezone(timezone.utc)

    if start >= end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"metrics_start_time ({start.isoformat()}) must be strictly before "
                f"metrics_end_time ({end.isoformat()})."
            ),
        )
    return start, end


CostDateRangeDep = Annotated[Tuple[date, date], Depends(_cost_date_range)]
MetricsTimeRangeDep = Annotated[Tuple[datetime, datetime], Depends(_metrics_time_range)]


@router.get(
    "/resources",
    response_model=ResourceIntelligenceResponse,
    status_code=status.HTTP_200_OK,
    summary="Unified resource intelligence",
    description=(
        "Return normalized intelligence records combining inventory metadata, "
        "allocated cost correlation, and CloudWatch metrics for supported "
        "resource types (EC2, EBS, RDS, Aurora cluster, Lambda).\n\n"
        "Missing cost or metrics are represented as null/empty — never zero-filled. "
        "Per-resource metrics failures do not fail the entire response."
    ),
)
async def get_resource_intelligence(
    current_user: ActiveUserDep,
    service: Annotated[ResourceIntelligenceService, Depends(_get_intelligence_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    cost_date_range: CostDateRangeDep,
    metrics_time_range: MetricsTimeRangeDep,
    resource_type: Annotated[
        Optional[str],
        Query(description="Filter by inventory resource type (e.g. ec2:instance)."),
    ] = None,
    service_filter: Annotated[
        Optional[str],
        Query(alias="service", description="Filter by inventory service label."),
    ] = None,
    region: Annotated[
        Optional[str],
        Query(description="Filter by AWS region."),
    ] = None,
) -> ResourceIntelligenceResponse:
    cost_start, cost_end = cost_date_range
    metrics_start, metrics_end = metrics_time_range
    return await service.get_resources(
        user_id=current_user.id,
        account_id=account_id,
        cost_start_date=cost_start,
        cost_end_date=cost_end,
        metrics_start_time=metrics_start,
        metrics_end_time=metrics_end,
        resource_type=resource_type,
        service=service_filter,
        region=region,
    )
