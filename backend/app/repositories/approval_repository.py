"""
ApprovalRequest repository.
"""
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approval_request import ApprovalRequest
from app.models.enums import ApprovalStatus
from app.repositories.base import AsyncBaseRepository


class ApprovalRequestRepository(AsyncBaseRepository[ApprovalRequest]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ApprovalRequest, session)

    async def get_by_id_locked(self, entity_id: int) -> Optional[ApprovalRequest]:
        """Fetch a row with a pessimistic write-lock (SELECT … FOR UPDATE).

        Prevents two concurrent transactions from both reading ``status=pending``
        and both proceeding to approve/reject the same request.
        """
        stmt = (
            select(ApprovalRequest)
            .where(ApprovalRequest.id == entity_id)
            .with_for_update()
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_account_id(
        self,
        aws_account_id: int,
        *,
        status: Optional[ApprovalStatus] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[ApprovalRequest]:
        stmt = select(ApprovalRequest).where(ApprovalRequest.aws_account_id == aws_account_id)
        if status is not None:
            stmt = stmt.where(ApprovalRequest.status == status)
        stmt = stmt.order_by(ApprovalRequest.created_at.desc()).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_by_account_ids(
        self,
        aws_account_ids: List[int],
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[ApprovalRequest]:
        """List approval requests for a set of account IDs (used for user-scoped queries)."""
        if not aws_account_ids:
            return []
        stmt = (
            select(ApprovalRequest)
            .where(ApprovalRequest.aws_account_id.in_(aws_account_ids))
            .order_by(ApprovalRequest.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_active_by_resource_and_rule(
        self,
        aws_account_id: int,
        resource_id: str,
        rule_id: str,
    ) -> Optional[ApprovalRequest]:
        """Find any pending, approved, or executing approval request for the resource and rule."""
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.aws_account_id == aws_account_id,
            ApprovalRequest.resource_id == resource_id,
            ApprovalRequest.rule_id == rule_id,
            ApprovalRequest.status.in_([
                ApprovalStatus.PENDING,
                ApprovalStatus.APPROVED,
                ApprovalStatus.EXECUTING,
            ]),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_any_by_resource_and_rule(
        self,
        aws_account_id: int,
        resource_id: str,
        rule_id: str,
    ) -> Optional[ApprovalRequest]:
        """Find any approval request for the resource and rule regardless of status."""
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.aws_account_id == aws_account_id,
            ApprovalRequest.resource_id == resource_id,
            ApprovalRequest.rule_id == rule_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()
