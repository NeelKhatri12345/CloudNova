"""
AWS integration service - orchestrates AWS operations for CloudNova.
"""
from typing import Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSSessionConfig,
    AWSSessionManager,
    CostExplorerService,
    EC2Service,
    STSService,
)
from app.models.aws_account import AWSAccount
from app.repositories.aws_account_repository import AWSAccountRepository


class AWSIntegrationService:
    """
    Service layer for AWS integrations.
    
    Orchestrates AWS operations using the AWS integration layer.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.aws_accounts_repo = AWSAccountRepository(session)
        
        # Initialize AWS components
        self.session_manager = AWSSessionManager()
        self.client_factory = AWSClientFactory(self.session_manager)

    def _get_assume_role_config(self, aws_account: AWSAccount) -> Optional[AWSAssumeRoleConfig]:
        """Create assume role config from AWS account model."""
        if not aws_account.role_arn:
            return None
            
        return AWSAssumeRoleConfig(
            role_arn=aws_account.role_arn,
            role_session_name=f"CloudNova-{aws_account.aws_account_id}",
        )

    def _get_session_config(self, aws_account: AWSAccount) -> AWSSessionConfig:
        """Create session config from AWS account model."""
        return AWSSessionConfig(region_name=aws_account.default_region)

    async def validate_aws_account_access(self, aws_account_id: int) -> Dict[str, any]:
        """
        Validate access to an AWS account.
        
        Args:
            aws_account_id: Database ID of the AWS account
            
        Returns:
            Dict with validation results
            
        Raises:
            ValueError: If account not found
            AWSIntegrationError: If AWS validation fails
        """
        aws_account = await self.aws_accounts_repo.get_by_id(aws_account_id)
        if not aws_account:
            raise ValueError(f"AWS account {aws_account_id} not found")

        assume_role_config = self._get_assume_role_config(aws_account)
        session_config = self._get_session_config(aws_account)
        
        # Create STS service and validate credentials
        sts_service = STSService(
            self.client_factory,
            assume_role_config=assume_role_config,
            session_config=session_config,
        )
        
        caller_identity = sts_service.get_caller_identity()
        
        return {
            "aws_account_id": aws_account.aws_account_id,
            "validation_successful": True,
            "caller_identity": caller_identity,
        }

    async def get_aws_regions(self, aws_account_id: int) -> List[Dict[str, str]]:
        """
        Get available AWS regions for an account.
        
        Args:
            aws_account_id: Database ID of the AWS account
            
        Returns:
            List of AWS regions
            
        Raises:
            ValueError: If account not found
            AWSIntegrationError: If AWS operation fails
        """
        aws_account = await self.aws_accounts_repo.get_by_id(aws_account_id)
        if not aws_account:
            raise ValueError(f"AWS account {aws_account_id} not found")

        assume_role_config = self._get_assume_role_config(aws_account)
        session_config = self._get_session_config(aws_account)
        
        ec2_service = EC2Service(
            self.client_factory,
            assume_role_config=assume_role_config,
            session_config=session_config,
        )
        
        return ec2_service.describe_regions()

    async def get_ec2_instances(
        self,
        aws_account_id: int,
        region_name: Optional[str] = None,
        instance_ids: Optional[List[str]] = None,
    ) -> List[Dict[str, any]]:
        """
        Get EC2 instances for an AWS account.
        
        Args:
            aws_account_id: Database ID of the AWS account
            region_name: Optional region override
            instance_ids: Optional list of specific instance IDs
            
        Returns:
            List of EC2 instances
            
        Raises:
            ValueError: If account not found
            AWSIntegrationError: If AWS operation fails
        """
        aws_account = await self.aws_accounts_repo.get_by_id(aws_account_id)
        if not aws_account:
            raise ValueError(f"AWS account {aws_account_id} not found")

        assume_role_config = self._get_assume_role_config(aws_account)
        
        # Use provided region or account default
        session_config = AWSSessionConfig(
            region_name=region_name or aws_account.default_region
        )
        
        ec2_service = EC2Service(
            self.client_factory,
            assume_role_config=assume_role_config,
            session_config=session_config,
        )
        
        return ec2_service.describe_instances(
            instance_ids=instance_ids,
            region_name=region_name,
        )

    async def get_cost_data(
        self,
        aws_account_id: int,
        start_date: str,
        end_date: str,
        granularity: str = "DAILY",
        group_by_service: bool = True,
    ) -> Dict[str, any]:
        """
        Get cost data for an AWS account.
        
        Args:
            aws_account_id: Database ID of the AWS account
            start_date: Start date (YYYY-MM-DD format)
            end_date: End date (YYYY-MM-DD format)
            granularity: Time granularity (DAILY, MONTHLY)
            group_by_service: Whether to group results by service
            
        Returns:
            Dict with cost data
            
        Raises:
            ValueError: If account not found or date format invalid
            AWSIntegrationError: If AWS operation fails
        """
        aws_account = await self.aws_accounts_repo.get_by_id(aws_account_id)
        if not aws_account:
            raise ValueError(f"AWS account {aws_account_id} not found")

        from datetime import datetime
        try:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
            end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(f"Invalid date format: {exc}") from exc

        assume_role_config = self._get_assume_role_config(aws_account)
        
        # Cost Explorer is always in us-east-1
        session_config = AWSSessionConfig(region_name="us-east-1")
        
        cost_service = CostExplorerService(
            self.client_factory,
            assume_role_config=assume_role_config,
            session_config=session_config,
        )
        
        group_by = [{"Type": "DIMENSION", "Key": "SERVICE"}] if group_by_service else None
        
        return cost_service.get_cost_and_usage(
            start_date=start_dt,
            end_date=end_dt,
            granularity=granularity,
            group_by=group_by,
        )

    async def get_rightsizing_recommendations(
        self,
        aws_account_id: int,
        service: str = "EC2-Instance",
    ) -> Dict[str, any]:
        """
        Get rightsizing recommendations for an AWS account.
        
        Args:
            aws_account_id: Database ID of the AWS account
            service: Service to get recommendations for
            
        Returns:
            Dict with rightsizing recommendations
            
        Raises:
            ValueError: If account not found
            AWSIntegrationError: If AWS operation fails
        """
        aws_account = await self.aws_accounts_repo.get_by_id(aws_account_id)
        if not aws_account:
            raise ValueError(f"AWS account {aws_account_id} not found")

        assume_role_config = self._get_assume_role_config(aws_account)
        
        # Cost Explorer is always in us-east-1
        session_config = AWSSessionConfig(region_name="us-east-1")
        
        cost_service = CostExplorerService(
            self.client_factory,
            assume_role_config=assume_role_config,
            session_config=session_config,
        )
        
        return cost_service.get_rightsizing_recommendation(service=service)

    def clear_aws_session_cache(self, aws_account_id: Optional[int] = None) -> None:
        """
        Clear cached AWS sessions.
        
        Args:
            aws_account_id: If provided, clear cache only for this account.
                          If None, clear all cached sessions.
        """
        if aws_account_id is None:
            self.session_manager.clear_cached_sessions()
        else:
            # This would require looking up the role ARN from the account
            # For now, clear all sessions
            self.session_manager.clear_cached_sessions()