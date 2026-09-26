"""
OptimizationExecutor — abstract base class for all rule executors.

Contract
────────
Each concrete executor:
  - declares a ``rule_id`` class attribute matching the optimization rule
  - implements ``execute(session, request, dry_run=True) -> ExecutionResult``
  - MUST NOT call any AWS mutation API when dry_run=True (or configuration disabled)
  - returns a fully-populated ExecutionResult on both success and failure
"""

from __future__ import annotations

import abc
from typing import TYPE_CHECKING, Any

from app.services.execution.result import ExecutionResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.approval_request import ApprovalRequest


async def get_aws_client(
    session: AsyncSession,
    request: ApprovalRequest,
    service_name: str,
) -> Any:
    """Helper function to create a configured AWS service client using the
    AWS account and region of the given ApprovalRequest.
    """
    from app.repositories.aws_account_repository import AWSAccountRepository
    from app.integrations.aws.session_manager import AWSSessionManager
    from app.integrations.aws.client_factory import AWSClientFactory
    from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

    account_repo = AWSAccountRepository(session)
    account = await account_repo.get_by_id(request.aws_account_id)
    if not account:
        raise ValueError(f"AWS Account not found for id {request.aws_account_id}")

    session_manager = AWSSessionManager()
    client_factory = AWSClientFactory(session_manager)

    assume_role_config = None
    if account.role_arn:
        assume_role_config = AWSAssumeRoleConfig(
            role_arn=account.role_arn,
            role_session_name=f"CloudNova-{account.aws_account_id}",
        )

    session_config = AWSSessionConfig(region_name=request.region)
    return client_factory.create_client(
        service_name,
        assume_role_config=assume_role_config,
        session_config=session_config,
        region_name=request.region,
    )


class OptimizationExecutor(abc.ABC):
    """Abstract base class for per-rule execution logic."""

    #: Must match the ``rule_id`` stored on ``ApprovalRequest``.
    rule_id: str

    @abc.abstractmethod
    async def execute(
        self,
        session: AsyncSession,
        request: "ApprovalRequest",
        *,
        dry_run: bool = True,
    ) -> ExecutionResult:
        """Execute (or simulate) the optimization action for *request*.

        Parameters
        ----------
        session:
            Database session.
        request:
            The approved ``ApprovalRequest`` ORM object.
        dry_run:
            When ``True`` (default), NO AWS mutation API must be called.
            The executor returns what *would* happen.
        """
