"""
CloudResource repository — persistence for the unified cloud resource table.
"""
from typing import Dict, List, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cloud_resource import CloudResource
from app.repositories.base import AsyncBaseRepository


class CloudResourceRepository(AsyncBaseRepository[CloudResource]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(CloudResource, session)

    # ------------------------------------------------------------------
    # Upsert: insert or update on (aws_account_db_id, resource_id, resource_type)
    # ------------------------------------------------------------------
    async def upsert(self, data: dict) -> CloudResource:
        """Insert a new resource or update an existing one based on the
        unique constraint (aws_account_db_id, resource_id, resource_type).
        """
        stmt = select(CloudResource).where(
            CloudResource.aws_account_db_id == data["aws_account_db_id"],
            CloudResource.resource_id == data["resource_id"],
            CloudResource.resource_type == data["resource_type"],
        )
        result = await self.session.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self.session.flush()
            return existing

        resource = CloudResource(**data)
        self.session.add(resource)
        await self.session.flush()
        return resource

    async def bulk_upsert(self, items: List[dict]) -> int:
        """Upsert many resources in one transaction. Returns count saved."""
        count = await self.bulk_upsert_raw(items)
        await self.session.commit()
        return count

    async def get_existing_keys(self, aws_account_db_id: int) -> set[tuple[str, str]]:
        """Fetch all existing (resource_id, resource_type) tuples for an account in a single query."""
        stmt = select(CloudResource.resource_id, CloudResource.resource_type).where(
            CloudResource.aws_account_db_id == aws_account_db_id
        )
        result = await self.session.execute(stmt)
        return {(row[0], row[1]) for row in result.all()}

    async def bulk_upsert_raw(self, items: List[dict]) -> int:
        """Bulk upsert raw resource dicts using PostgreSQL INSERT ... ON CONFLICT DO UPDATE.
        Does not commit the transaction, only flushes changes to the DB session.
        """
        if not items:
            return 0
            
        from sqlalchemy.dialects.postgresql import insert
        from sqlalchemy import func
        
        stmt = insert(CloudResource).values(items)
        update_cols = {
            "aws_account_id": stmt.excluded.aws_account_id,
            "service": stmt.excluded.service,
            "region": stmt.excluded.region,
            "name": stmt.excluded.name,
            "status": stmt.excluded.status,
            "arn": stmt.excluded.arn,
            "tags": stmt.excluded.tags,
            "resource_metadata": stmt.excluded.resource_metadata,
            "discovered_at": stmt.excluded.discovered_at,
            "updated_at": func.now(),
        }
        stmt = stmt.on_conflict_do_update(
            index_elements=["aws_account_db_id", "resource_id", "resource_type"],
            set_=update_cols,
        )
        await self.session.execute(stmt)
        await self.session.flush()
        return len(items)

    # ------------------------------------------------------------------
    # Queries scoped to account(s)
    # ------------------------------------------------------------------
    async def list_by_account(
        self,
        aws_account_db_id: int,
        *,
        resource_type: Optional[str] = None,
        service: Optional[str] = None,
        region: Optional[str] = None,
    ) -> List[CloudResource]:
        stmt = select(CloudResource).where(
            CloudResource.aws_account_db_id == aws_account_db_id,
        )
        if resource_type:
            stmt = stmt.where(CloudResource.resource_type == resource_type)
        if service:
            stmt = stmt.where(CloudResource.service == service)
        if region:
            stmt = stmt.where(CloudResource.region == region)
        stmt = stmt.order_by(CloudResource.resource_type, CloudResource.name)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_by_user_accounts(
        self,
        account_ids: List[int],
        *,
        resource_type: Optional[str] = None,
        service: Optional[str] = None,
        region: Optional[str] = None,
    ) -> List[CloudResource]:
        """Return cloud resources across multiple account database IDs."""
        if not account_ids:
            return []
        stmt = select(CloudResource).where(
            CloudResource.aws_account_db_id.in_(account_ids),
        )
        if resource_type:
            stmt = stmt.where(CloudResource.resource_type == resource_type)
        if service:
            stmt = stmt.where(CloudResource.service == service)
        if region:
            stmt = stmt.where(CloudResource.region == region)
        stmt = stmt.order_by(CloudResource.resource_type, CloudResource.name)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_resource_id(
        self,
        aws_account_db_id: int,
        resource_id: str,
        resource_type: str,
    ) -> Optional[CloudResource]:
        """Fetch a single resource by its unique identity triple."""
        stmt = select(CloudResource).where(
            CloudResource.aws_account_db_id == aws_account_db_id,
            CloudResource.resource_id == resource_id,
            CloudResource.resource_type == resource_type,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    # ------------------------------------------------------------------
    # Stale-resource pruning
    # ------------------------------------------------------------------
    async def delete_stale(
        self,
        aws_account_db_id: int,
        resource_type: str,
        active_resource_ids: List[str],
        regions: Optional[List[str]] = None,
        auto_commit: bool = True,
    ) -> int:
        """Delete resources that were not seen in the latest sync."""
        if not active_resource_ids:
            # Nothing seen → delete everything of this type for the account
            stmt = delete(CloudResource).where(
                CloudResource.aws_account_db_id == aws_account_db_id,
                CloudResource.resource_type == resource_type,
            )
        else:
            stmt = delete(CloudResource).where(
                CloudResource.aws_account_db_id == aws_account_db_id,
                CloudResource.resource_type == resource_type,
                CloudResource.resource_id.notin_(active_resource_ids),
            )
        if regions:
            stmt = stmt.where(CloudResource.region.in_(regions))
            
        result = await self.session.execute(stmt)
        if auto_commit:
            await self.session.commit()
        else:
            await self.session.flush()
        return result.rowcount
