"""
Recommendation repository.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RecommendationStatus
from app.models.recommendation import Recommendation
from app.repositories.base import AsyncBaseRepository


class RecommendationRepository(AsyncBaseRepository[Recommendation]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Recommendation, session)

    async def list_by_account_id(
        self,
        aws_account_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[Recommendation]:
        return await self.list(
            skip=skip,
            limit=limit,
            filters={"aws_account_id": aws_account_id},
        )

    async def list_by_status(
        self,
        aws_account_id: int,
        status: RecommendationStatus,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[Recommendation]:
        stmt = (
            select(Recommendation)
            .where(
                Recommendation.aws_account_id == aws_account_id,
                Recommendation.status == status,
            )
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_resource_id(
        self,
        aws_account_id: int,
        resource_id: str,
    ) -> Optional[Recommendation]:
        stmt = select(Recommendation).where(
            Recommendation.aws_account_id == aws_account_id,
            Recommendation.resource_id == resource_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
