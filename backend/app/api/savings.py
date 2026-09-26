"""
Savings measurement API.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.savings import (
    SavingsMeasurementListResponse,
    SavingsMeasurementResponse,
    SavingsSummaryResponse,
)
from app.services.savings_measurement_service import SavingsMeasurementService

router = APIRouter(
    prefix="/savings",
    tags=["Savings"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_savings_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SavingsMeasurementService:
    return SavingsMeasurementService(session)


@router.get(
    "/measurements",
    response_model=SavingsMeasurementListResponse,
    status_code=status.HTTP_200_OK,
    summary="List savings measurements for an account",
)
async def list_savings_measurements(
    current_user: ActiveUserDep,
    service: Annotated[SavingsMeasurementService, Depends(_get_savings_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    refresh: Annotated[
        bool,
        Query(description="Recompute measurements for executed approvals."),
    ] = False,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> SavingsMeasurementListResponse:
    return await service.list_for_account(
        current_user.id,
        account_id,
        skip=skip,
        limit=limit,
        refresh=refresh,
    )


@router.get(
    "/measurements/{approval_request_id}",
    response_model=SavingsMeasurementResponse,
    status_code=status.HTTP_200_OK,
    summary="Get or compute savings measurement for one approval",
)
async def get_savings_measurement(
    current_user: ActiveUserDep,
    service: Annotated[SavingsMeasurementService, Depends(_get_savings_service)],
    approval_request_id: int,
) -> SavingsMeasurementResponse:
    return await service.measure_for_approval(current_user.id, approval_request_id)


@router.get(
    "/summary",
    response_model=SavingsSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Estimated vs realized savings summary",
)
async def get_savings_summary(
    current_user: ActiveUserDep,
    service: Annotated[SavingsMeasurementService, Depends(_get_savings_service)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
) -> SavingsSummaryResponse:
    return await service.get_summary(current_user.id, account_id)
