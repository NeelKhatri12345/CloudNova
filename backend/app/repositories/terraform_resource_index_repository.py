"""
Terraform resource index repository.
"""
from typing import List

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.terraform_resource_index import TerraformResourceIndexEntry
from app.repositories.base import AsyncBaseRepository


class TerraformResourceIndexRepository(AsyncBaseRepository[TerraformResourceIndexEntry]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(TerraformResourceIndexEntry, session)

    async def delete_by_binding_id(self, terraform_binding_id: int) -> None:
        stmt = delete(TerraformResourceIndexEntry).where(
            TerraformResourceIndexEntry.terraform_binding_id == terraform_binding_id,
        )
        await self.session.execute(stmt)
        await self.session.commit()

    async def bulk_create(self, rows: List[dict]) -> int:
        if not rows:
            return 0
        for row in rows:
            self.session.add(TerraformResourceIndexEntry(**row))
        await self.session.commit()
        return len(rows)

    async def find_by_resource(
        self,
        aws_account_id: int,
        aws_resource_id: str,
        cloud_resource_type: str | None = None,
    ) -> List[TerraformResourceIndexEntry]:
        stmt = select(TerraformResourceIndexEntry).where(
            TerraformResourceIndexEntry.aws_account_id == aws_account_id,
            TerraformResourceIndexEntry.aws_resource_id == aws_resource_id,
        )
        if cloud_resource_type:
            stmt = stmt.where(
                TerraformResourceIndexEntry.cloud_resource_type == cloud_resource_type,
            )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
