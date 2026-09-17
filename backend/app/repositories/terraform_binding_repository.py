"""
Terraform binding repository.
"""
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.terraform_binding import TerraformBinding
from app.repositories.base import AsyncBaseRepository


class TerraformBindingRepository(AsyncBaseRepository[TerraformBinding]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(TerraformBinding, session)

    async def get_by_id_for_account(
        self,
        binding_id: int,
        aws_account_id: int,
    ) -> Optional[TerraformBinding]:
        stmt = select(TerraformBinding).where(
            TerraformBinding.id == binding_id,
            TerraformBinding.aws_account_id == aws_account_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_account_id(
        self,
        aws_account_id: int,
        *,
        enabled_only: bool = False,
        skip: int = 0,
        limit: int = 100,
    ) -> List[TerraformBinding]:
        stmt = select(TerraformBinding).where(
            TerraformBinding.aws_account_id == aws_account_id,
        )
        if enabled_only:
            stmt = stmt.where(TerraformBinding.is_enabled.is_(True))
        stmt = stmt.order_by(TerraformBinding.name).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
