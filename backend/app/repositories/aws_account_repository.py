"""
AWS account repository.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.aws_account import AWSAccount
from app.repositories.base import AsyncBaseRepository


class AWSAccountRepository(AsyncBaseRepository[AWSAccount]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(AWSAccount, session)

    async def get_by_id_for_user(
        self,
        account_id: int,
        user_id: int,
    ) -> Optional[AWSAccount]:
        stmt = select(AWSAccount).where(
            AWSAccount.id == account_id,
            AWSAccount.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_aws_account_id(
        self,
        aws_account_id: str,
        *,
        user_id: Optional[int] = None,
        active_only: bool = False,
    ) -> Optional[AWSAccount]:
        stmt = select(AWSAccount).where(AWSAccount.aws_account_id == aws_account_id)
        if user_id is not None:
            stmt = stmt.where(AWSAccount.user_id == user_id)
        if active_only:
            stmt = stmt.where(AWSAccount.is_active.is_(True))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_user_id(
        self,
        user_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
        active_only: bool = False,
    ) -> List[AWSAccount]:
        filters: dict = {"user_id": user_id}
        if active_only:
            filters["is_active"] = True
        return await self.list(skip=skip, limit=limit, filters=filters)
