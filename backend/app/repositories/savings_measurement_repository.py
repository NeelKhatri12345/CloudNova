"""
SavingsMeasurement repository.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.savings_measurement import SavingsMeasurement
from app.repositories.base import AsyncBaseRepository


class SavingsMeasurementRepository(AsyncBaseRepository[SavingsMeasurement]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(SavingsMeasurement, session)

    async def get_by_approval_request_id(
        self,
        approval_request_id: int,
    ) -> Optional[SavingsMeasurement]:
        stmt = select(SavingsMeasurement).where(
            SavingsMeasurement.approval_request_id == approval_request_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_account_id(
        self,
        aws_account_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[SavingsMeasurement]:
        stmt = (
            select(SavingsMeasurement)
            .where(SavingsMeasurement.aws_account_id == aws_account_id)
            .order_by(SavingsMeasurement.updated_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def upsert(self, data: dict) -> SavingsMeasurement:
        """Insert or update by approval_request_id (idempotent)."""
        approval_request_id = data["approval_request_id"]
        existing = await self.get_by_approval_request_id(approval_request_id)
        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self.session.commit()
            await self.session.refresh(existing)
            return existing

        instance = SavingsMeasurement(**data)
        self.session.add(instance)
        await self.session.commit()
        await self.session.refresh(instance)
        return instance
