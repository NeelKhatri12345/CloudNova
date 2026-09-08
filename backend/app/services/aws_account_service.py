"""
AWS account management service.
"""
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSIntegrationError,
    AWSSessionConfig,
    AWSSessionManager,
)
from app.integrations.aws.services import IAMService, STSService
from app.integrations.aws.utils import validate_aws_account_id, validate_role_arn
from app.models.aws_account import AWSAccount
from app.models.user import User
from app.repositories.aws_account_repository import AWSAccountRepository
from app.schemas.aws_account import AWSAccountConnect, AWSAccountConnectResponse

logger = get_logger(__name__)


def _verify_aws_role_sync(role_arn: str, region: str) -> Tuple[str, Optional[str]]:
    """Blocking AWS AssumeRole + identity lookup (runs in a thread pool)."""
    session_manager = AWSSessionManager()
    client_factory = AWSClientFactory(session_manager)

    assume_role_config = AWSAssumeRoleConfig(
        role_arn=role_arn,
        role_session_name="CloudNova-Connection-Test",
        duration_seconds=900,
    )
    session_config = AWSSessionConfig(region_name=region)

    sts_service = STSService(
        client_factory,
        assume_role_config=assume_role_config,
        session_config=session_config,
    )

    identity = sts_service.get_caller_identity()
    aws_account_id = identity.get("account", "")
    if not aws_account_id or not validate_aws_account_id(aws_account_id):
        raise AWSIntegrationError(
            "Invalid AWS account ID returned from GetCallerIdentity",
            service="sts",
            operation="get_caller_identity",
        )

    account_alias: Optional[str] = None
    try:
        iam_service = IAMService(
            client_factory,
            assume_role_config=assume_role_config,
            session_config=session_config,
        )
        aliases = iam_service.list_account_aliases()
        if aliases:
            account_alias = aliases[0]
    except Exception as exc:
        logger.warning("Could not retrieve account alias (non-critical): %s", exc)

    return aws_account_id, account_alias


class AWSAccountService:
    """Service for managing AWS account connections."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.aws_accounts_repo = AWSAccountRepository(session)
        self._session_manager: AWSSessionManager | None = None
        self._client_factory: AWSClientFactory | None = None

    @property
    def session_manager(self) -> AWSSessionManager:
        if self._session_manager is None:
            self._session_manager = AWSSessionManager()
        return self._session_manager

    @property
    def client_factory(self) -> AWSClientFactory:
        if self._client_factory is None:
            self._client_factory = AWSClientFactory(self.session_manager)
        return self._client_factory

    async def connect_aws_account(
        self,
        user: User,
        connection_data: AWSAccountConnect,
    ) -> AWSAccountConnectResponse:
        """
        Connect an AWS account using AssumeRole.
        
        Args:
            user: The user connecting the account
            connection_data: Connection details (role_arn, region)
            
        Returns:
            Connection response with account details
            
        Raises:
            HTTPException: If connection fails or account already exists
        """
        logger.info(
            "Attempting to connect AWS account for user %s with role %s",
            user.id,
            connection_data.role_arn
        )

        # Validate role ARN format
        if not validate_role_arn(connection_data.role_arn):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid IAM role ARN format"
            )

        try:
            # Step 1: Test AssumeRole and get caller identity (blocking AWS I/O off event loop)
            aws_account_id, account_alias = await run_blocking(
                _verify_aws_role_sync,
                connection_data.role_arn,
                connection_data.region,
            )
            
            # Step 2: Check for duplicates (active connections only)
            await self._check_duplicate_account(user.id, aws_account_id)
            
            # Step 3: Save or reactivate account in database
            await self._save_or_reactivate_aws_account(
                user=user,
                aws_account_id=aws_account_id,
                account_alias=account_alias,
                role_arn=connection_data.role_arn,
                region=connection_data.region,
            )
            
            logger.info(
                "Successfully connected AWS account %s for user %s",
                aws_account_id,
                user.id
            )
            
            return AWSAccountConnectResponse(
                account_id=aws_account_id,
                alias=account_alias,
                region=connection_data.region,
                status="connected",
                message="AWS account connected successfully"
            )
            
        except AWSIntegrationError as exc:
            logger.error(
                "AWS integration error while connecting account: %s",
                exc,
                extra={
                    "user_id": user.id,
                    "role_arn": connection_data.role_arn,
                    "aws_error_code": exc.aws_error_code,
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to assume role: {exc}"
            ) from exc
            
        except HTTPException:
            # Re-raise HTTP exceptions as-is
            raise
            
        except Exception as exc:
            logger.error(
                "Unexpected error connecting AWS account: %s",
                exc,
                extra={"user_id": user.id, "role_arn": connection_data.role_arn}
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Internal server error while connecting AWS account"
            ) from exc

    async def _check_duplicate_account(self, user_id: int, aws_account_id: str) -> None:
        """
        Check if the AWS account is already connected for this user.
        
        Args:
            user_id: User ID
            aws_account_id: AWS account ID to check
            
        Raises:
            HTTPException: If account already exists
        """
        existing_account = await self.aws_accounts_repo.get_by_aws_account_id(
            aws_account_id,
            user_id=user_id,
            active_only=True,
        )
        
        if existing_account:
            logger.warning(
                "AWS account %s already connected for user %s",
                aws_account_id,
                user_id
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"AWS account {aws_account_id} is already connected"
            )

    async def _save_or_reactivate_aws_account(
        self,
        user: User,
        aws_account_id: str,
        account_alias: Optional[str],
        role_arn: str,
        region: str,
    ) -> AWSAccount:
        """
        Create a new AWS account row or reactivate a previously disconnected one.

        Disconnected accounts are soft-deleted (``is_active=False``). Reconnecting
        the same AWS account must revive that row instead of inserting a duplicate.
        """
        existing = await self.aws_accounts_repo.get_by_aws_account_id(
            aws_account_id,
            user_id=user.id,
        )

        if existing is not None and not existing.is_active:
            logger.info(
                "Reactivating previously disconnected AWS account %s for user %s",
                aws_account_id,
                user.id,
            )
            account = await self.aws_accounts_repo.update(
                existing.id,
                {
                    "is_active": True,
                    "account_name": account_alias,
                    "role_arn": role_arn,
                    "default_region": region,
                },
            )
            if account is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to reactivate AWS account",
                )
            return account

        return await self._save_aws_account(
            user=user,
            aws_account_id=aws_account_id,
            account_alias=account_alias,
            role_arn=role_arn,
            region=region,
        )

    async def _save_aws_account(
        self,
        user: User,
        aws_account_id: str,
        account_alias: Optional[str],
        role_arn: str,
        region: str,
    ) -> AWSAccount:
        """
        Save AWS account to the database.
        
        Args:
            user: User object
            aws_account_id: AWS account ID
            account_alias: Account alias (if available)
            role_arn: IAM role ARN
            region: Default region
            
        Returns:
            Created account data
            
        Raises:
            HTTPException: If database save fails
        """
        try:
            account_data = {
                "user_id": user.id,
                "aws_account_id": aws_account_id,
                "account_name": account_alias,
                "role_arn": role_arn,
                "default_region": region,
                "is_active": True,
            }
            
            account = await self.aws_accounts_repo.create(account_data)
            
            logger.info(
                "Saved AWS account to database: account_id=%s, db_id=%s",
                aws_account_id,
                account.id
            )
            
            return account
            
        except IntegrityError as exc:
            logger.error(
                "Database integrity error saving AWS account: %s",
                exc,
                extra={"user_id": user.id, "aws_account_id": aws_account_id}
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="AWS account already exists"
            ) from exc
            
        except Exception as exc:
            logger.error(
                "Database error saving AWS account: %s",
                exc,
                extra={"user_id": user.id, "aws_account_id": aws_account_id}
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to save AWS account"
            ) from exc

    async def list_aws_accounts(self, user: User) -> List[AWSAccount]:
        """List active AWS accounts owned by the authenticated user."""
        return await self.aws_accounts_repo.list_by_user_id(
            user.id,
            active_only=True,
        )

    async def disconnect_aws_account(
        self,
        user: User,
        account_id: int,
    ) -> bool:
        """
        Disconnect (deactivate) an AWS account.
        
        Args:
            user: User object
            account_id: Database ID of the AWS account
            
        Returns:
            True if successful
            
        Raises:
            HTTPException: If account not found or not owned by user
        """
        account = await self.aws_accounts_repo.get_by_id_for_user(
            account_id,
            user.id,
        )
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found",
            )

        await self.aws_accounts_repo.update(account.id, {"is_active": False})
        
        # Clear any cached sessions for this account
        self.session_manager.clear_cached_sessions(role_arn=account.role_arn)
        
        logger.info(
            "Disconnected AWS account %s for user %s",
            account.aws_account_id,
            user.id
        )
        
        return True