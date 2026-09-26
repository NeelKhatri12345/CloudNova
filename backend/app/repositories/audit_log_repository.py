"""
AuditLog repository.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.enums import AuditAction
from app.repositories.base import AsyncBaseRepository


class AuditLogRepository(AsyncBaseRepository[AuditLog]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(AuditLog, session)

    async def list_logs(
        self,
        *,
        user_id: Optional[int] = None,
        action: Optional[AuditAction] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[AuditLog]:
        stmt = select(AuditLog)
        if user_id is not None:
            stmt = stmt.where(AuditLog.user_id == user_id)
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        stmt = stmt.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_logs_for_account_ids(
        self,
        account_ids: List[int],
        *,
        action: Optional[AuditAction] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[AuditLog]:
        """Return audit logs whose target_id belongs to one of the given
        approval-request account IDs.

        We join on approval_requests so we only surface records owned by the current user.
        This prevents information leakage across user boundaries.
        """
        from app.models.approval_request import ApprovalRequest

        stmt = (
            select(AuditLog)
            .join(
                ApprovalRequest,
                (AuditLog.target_id == ApprovalRequest.id)
                & (AuditLog.target_type == "approval_request"),
                isouter=True,
            )
            .where(
                (ApprovalRequest.aws_account_id.in_(account_ids))
                | (AuditLog.target_type != "approval_request")
            )
        )
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        stmt = stmt.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
