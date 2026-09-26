"""
Audit log API.

All audit records returned are scoped to the current user's AWS accounts,
preventing cross-user information leakage.
"""

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.models.enums import AuditAction
from app.schemas.approval import AuditLogListResponse
from app.services.audit_service import AuditService

router = APIRouter(
    prefix="/audit",
    tags=["Audit"],
    dependencies=[Depends(get_current_active_user)],
)


async def get_audit_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuditService:
    return AuditService(session)


@router.get(
    "/logs",
    response_model=AuditLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="View approval audit trails for the current user's accounts",
)
async def get_audit_logs(
    current_user: ActiveUserDep,
    service: Annotated[AuditService, Depends(get_audit_service)],
    action: Optional[AuditAction] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> AuditLogListResponse:
    # Use the user-scoped query so users only see their own approval audit history
    logs = await service.get_logs_for_user(
        current_user.id,
        action=action,
        skip=skip,
        limit=limit,
    )
    return AuditLogListResponse(logs=logs, total=len(logs))
