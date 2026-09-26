"""
Async repository base with generic CRUD operations.
"""

from typing import Any, Dict, Generic, List, Optional, Type, TypeVar

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.core.logging import get_logger

ModelType = TypeVar("ModelType", bound=Base)

logger = get_logger(__name__)


class AsyncBaseRepository(Generic[ModelType]):
    """Data-access layer for a single SQLAlchemy model."""

    def __init__(self, model: Type[ModelType], session: AsyncSession) -> None:
        self.model = model
        self.session = session

    async def get_by_id(self, entity_id: int) -> Optional[ModelType]:
        return await self.session.get(self.model, entity_id)

    async def list(
        self,
        *,
        skip: int = 0,
        limit: int = 100,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[ModelType]:
        stmt = select(self.model)
        stmt = self._apply_filters(stmt, filters)
        stmt = stmt.offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, data: Dict[str, Any]) -> ModelType:
        instance = self.model(**data)
        self.session.add(instance)
        await self.session.commit()
        await self.session.refresh(instance)
        logger.info("Created %s id=%s", self.model.__name__, instance.id)
        return instance

    async def update(self, entity_id: int, data: Dict[str, Any]) -> Optional[ModelType]:
        instance = await self.get_by_id(entity_id)
        if instance is None:
            return None
        for key, value in data.items():
            setattr(instance, key, value)
        await self.session.commit()
        await self.session.refresh(instance)
        logger.info("Updated %s id=%s", self.model.__name__, entity_id)
        return instance

    async def delete(self, entity_id: int) -> bool:
        instance = await self.get_by_id(entity_id)
        if instance is None:
            return False
        await self.session.delete(instance)
        await self.session.commit()
        logger.info("Deleted %s id=%s", self.model.__name__, entity_id)
        return True

    async def count(self, filters: Optional[Dict[str, Any]] = None) -> int:
        stmt = select(func.count()).select_from(self.model)
        stmt = self._apply_filters(stmt, filters)
        result = await self.session.execute(stmt)
        return int(result.scalar_one())

    async def exists(self, entity_id: int) -> bool:
        instance = await self.get_by_id(entity_id)
        return instance is not None

    def _apply_filters(self, stmt, filters: Optional[Dict[str, Any]]):
        if not filters:
            return stmt
        for key, value in filters.items():
            if hasattr(self.model, key):
                stmt = stmt.where(getattr(self.model, key) == value)
        return stmt
