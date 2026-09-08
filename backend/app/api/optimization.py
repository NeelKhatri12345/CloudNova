"""
Optimization API.

GET /optimization/findings — deterministic rule-based findings.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional, Tuple

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.intelligence import CostDateRangeDep, MetricsTimeRangeDep
from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.optimization import FindingSeverity, OptimizationFindingsResponse
from app.services.optimization_engine import OptimizationEngine

router = APIRouter(
    prefix="/optimization",
    tags=["Optimization"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_optimization_engine(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OptimizationEngine:
    return OptimizationEngine(session)


@router.get(
    "/findings",
    response_model=OptimizationFindingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Optimization findings",
    description=(
        "Return deterministic, explainable optimization findings for an account.\n\n"
        "Rules cover EC2 underutilization, unattached EBS, gp2→gp3 migration, "
        "and S3 lifecycle opportunities (when inventory metadata supports them).\n\n"
        "Missing metrics or cost never produce false recommendations — findings "
        "use ``confidence: insufficient_data`` instead."
    ),
)
async def get_optimization_findings(
    current_user: ActiveUserDep,
    engine: Annotated[OptimizationEngine, Depends(_get_optimization_engine)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    cost_date_range: CostDateRangeDep,
    metrics_time_range: MetricsTimeRangeDep,
    resource_type: Annotated[
        Optional[str],
        Query(description="Filter by resource type (e.g. ec2:instance, s3:bucket)."),
    ] = None,
    service_filter: Annotated[
        Optional[str],
        Query(alias="service", description="Filter by service label."),
    ] = None,
    region: Annotated[
        Optional[str],
        Query(description="Filter by AWS region."),
    ] = None,
    severity: Annotated[
        Optional[FindingSeverity],
        Query(description="Filter by finding severity."),
    ] = None,
) -> OptimizationFindingsResponse:
    cost_start, cost_end = cost_date_range
    metrics_start, metrics_end = metrics_time_range
    return await engine.get_findings(
        user_id=current_user.id,
        account_id=account_id,
        cost_start_date=cost_start,
        cost_end_date=cost_end,
        metrics_start_time=metrics_start,
        metrics_end_time=metrics_end,
        resource_type=resource_type,
        service=service_filter,
        region=region,
        severity=severity,
    )
