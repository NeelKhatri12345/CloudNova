"""
FastAPI dependencies (database session, repositories, cache).
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import CacheClient, get_cache
from app.core.database import get_async_session
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.cost_record_repository import CostRecordRepository
from app.repositories.recommendation_repository import RecommendationRepository
from app.repositories.user_repository import UserRepository
from app.repositories.approval_repository import ApprovalRequestRepository
from app.repositories.audit_log_repository import AuditLogRepository


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_async_session():
        yield session


def get_cache_client() -> CacheClient:
    return get_cache()


def get_user_repository(session: AsyncSession) -> UserRepository:
    return UserRepository(session)


def get_aws_account_repository(session: AsyncSession) -> AWSAccountRepository:
    return AWSAccountRepository(session)


def get_cost_record_repository(session: AsyncSession) -> CostRecordRepository:
    return CostRecordRepository(session)


def get_recommendation_repository(session: AsyncSession) -> RecommendationRepository:
    return RecommendationRepository(session)


def get_approval_repository(session: AsyncSession) -> ApprovalRequestRepository:
    return ApprovalRequestRepository(session)


def get_audit_log_repository(session: AsyncSession) -> AuditLogRepository:
    return AuditLogRepository(session)

