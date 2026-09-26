"""
Audit log service.
"""

from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.enums import AuditAction
from app.repositories.audit_log_repository import AuditLogRepository


class AuditService:
    def __init__(self, session: AsyncSession) -> None:
        self.repository = AuditLogRepository(session)

    async def log(
        self,
        *,
        user_id: Optional[int],
        action: AuditAction,
        target_type: str,
        target_id: Optional[int],
        details: Dict[str, Any],
    ) -> AuditLog:
        """Create and persist an audit log entry in the database."""
        return await self.repository.create(
            {
                "user_id": user_id,
                "action": action,
                "target_type": target_type,
                "target_id": target_id,
                "details": details,
            }
        )

    async def get_logs(
        self,
        *,
        user_id: Optional[int] = None,
        action: Optional[AuditAction] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[AuditLog]:
        """Admin/unrestricted log retrieval (internal use only)."""
        return await self.repository.list_logs(
            user_id=user_id,
            action=action,
            skip=skip,
            limit=limit,
        )

    async def get_logs_for_user(
        self,
        user_id: int,
        *,
        action: Optional[AuditAction] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[AuditLog]:
        """Return only audit logs for approval requests belonging to the user's accounts.

        This is the user-facing method that enforces data isolation so one user
        cannot see another user's approval history by browsing audit log IDs.
        """
        from app.repositories.aws_account_repository import AWSAccountRepository

        aws_repo = AWSAccountRepository(self.repository.session)
        accounts = await aws_repo.list(filters={"user_id": user_id})
        account_ids = [a.id for a in accounts]

        return await self.repository.list_logs_for_account_ids(
            account_ids,
            action=action,
            skip=skip,
            limit=limit,
        )
