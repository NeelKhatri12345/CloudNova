"""IacRemediationRun repository."""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import IacRemediationRunStatus
from app.models.iac_remediation_run import IacRemediationRun
from app.repositories.base import AsyncBaseRepository
from app.services.iac_remediation_state_machine import TERMINAL_IAC_REMEDIATION_STATUSES


class IacRemediationRunRepository(AsyncBaseRepository[IacRemediationRun]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(IacRemediationRun, session)

    async def get_by_id_locked(self, run_id: int) -> Optional[IacRemediationRun]:
        stmt = (
            select(IacRemediationRun)
            .where(IacRemediationRun.id == run_id)
            .with_for_update()
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_latest_for_approval(
        self,
        approval_request_id: int,
    ) -> Optional[IacRemediationRun]:
        stmt = (
            select(IacRemediationRun)
            .where(IacRemediationRun.approval_request_id == approval_request_id)
            .order_by(IacRemediationRun.created_at.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_active_for_approval(
        self,
        approval_request_id: int,
    ) -> Optional[IacRemediationRun]:
        stmt = select(IacRemediationRun).where(
            IacRemediationRun.approval_request_id == approval_request_id,
            IacRemediationRun.status.not_in(list(TERMINAL_IAC_REMEDIATION_STATUSES)),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_active_for_resource(
        self,
        aws_account_id: int,
        resource_id: str,
        rule_id: str,
    ) -> Optional[IacRemediationRun]:
        stmt = select(IacRemediationRun).where(
            IacRemediationRun.aws_account_id == aws_account_id,
            IacRemediationRun.resource_id == resource_id,
            IacRemediationRun.rule_id == rule_id,
            IacRemediationRun.status.not_in(list(TERMINAL_IAC_REMEDIATION_STATUSES)),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_account_id(
        self,
        aws_account_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
    ) -> List[IacRemediationRun]:
        stmt = (
            select(IacRemediationRun)
            .where(IacRemediationRun.aws_account_id == aws_account_id)
            .order_by(IacRemediationRun.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
