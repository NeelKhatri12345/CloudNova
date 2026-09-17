"""
ApprovalRequest API.

Security: every endpoint verifies ownership server-side via ApprovalService.
The service raises ValueError with descriptive messages; the API layer maps
these to appropriate HTTP status codes.
"""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.models.enums import ApprovalStatus
from app.schemas.approval import (
    ApprovalRequestCreate,
    ApprovalRequestListResponse,
    ApprovalRequestReject,
    ApprovalRequestResponse,
)
from app.services.approval_service import ApprovalService

router = APIRouter(
    prefix="/approvals",
    tags=["Approvals"],
    dependencies=[Depends(get_current_active_user)],
)


async def get_approval_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ApprovalService:
    return ApprovalService(session)


def _map_value_error(exc: ValueError) -> HTTPException:
    """Convert a service-layer ValueError to the most appropriate HTTP error."""
    msg = str(exc).lower()
    if "not found" in msg:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if "access denied" in msg:
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an execution approval request",
)
async def create_approval_request(
    current_user: ActiveUserDep,
    body: ApprovalRequestCreate,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> ApprovalRequestResponse:
    try:
        req = await service.create_request(
            aws_account_id=body.aws_account_id,
            requester_id=current_user.id,
            rule_id=body.rule_id,
            resource_id=body.resource_id,
            resource_type=body.resource_type,
            region=body.region,
            estimated_savings=body.estimated_savings,
            currency=body.currency,
            evidence=body.evidence,
            execution_mode=body.execution_mode,
        )
        return await service.to_response(req)
    except ValueError as exc:
        raise _map_value_error(exc)


@router.get(
    "",
    response_model=ApprovalRequestListResponse,
    status_code=status.HTTP_200_OK,
    summary="List approval requests for an AWS account",
)
async def list_approval_requests(
    current_user: ActiveUserDep,
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    service: Annotated[ApprovalService, Depends(get_approval_service)],
    status_filter: Optional[ApprovalStatus] = Query(None, alias="status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> ApprovalRequestListResponse:
    try:
        requests = await service.list_requests(
            aws_account_id=account_id,
            user_id=current_user.id,
            status=status_filter,
            skip=skip,
            limit=limit,
        )
        responses = [await service.to_response(r) for r in requests]
        return ApprovalRequestListResponse(requests=responses, total=len(responses))
    except ValueError as exc:
        raise _map_value_error(exc)


@router.get(
    "/{id}",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_200_OK,
    summary="Get details of a specific approval request",
)
async def get_approval_request(
    current_user: ActiveUserDep,
    id: int,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> ApprovalRequestResponse:
    try:
        req = await service.get_request(id, current_user.id)
        return await service.to_response(req)
    except ValueError as exc:
        raise _map_value_error(exc)


@router.post(
    "/{id}/approve",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve a request and trigger simulated execution",
)
async def approve_request(
    current_user: ActiveUserDep,
    id: int,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> ApprovalRequestResponse:
    try:
        req = await service.approve_request(id, current_user.id)
        return await service.to_response(req)
    except ValueError as exc:
        raise _map_value_error(exc)


@router.post(
    "/{id}/reject",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject an approval request with a required reason",
)
async def reject_request(
    current_user: ActiveUserDep,
    id: int,
    body: ApprovalRequestReject,
    service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> ApprovalRequestResponse:
    try:
        req = await service.reject_request(id, current_user.id, body.reason)
        return await service.to_response(req)
    except ValueError as exc:
        raise _map_value_error(exc)
