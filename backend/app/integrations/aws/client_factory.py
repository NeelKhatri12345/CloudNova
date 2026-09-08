"""
AWS client factory with centralized configuration and error handling.
"""
from typing import Any, Optional, Type, TypeVar

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.logging import get_logger
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import (
    AWSIntegrationError,
    AWSPermissionError,
    AWSResourceNotFoundError,
    AWSServiceUnavailableError,
)
from app.integrations.aws.session_manager import AWSSessionManager

logger = get_logger(__name__)

# Type variable for AWS clients
AWSClientType = TypeVar("AWSClientType")


class AWSClientFactory:
    """Factory for creating and configuring AWS service clients."""

    def __init__(
        self,
        session_manager: Optional[AWSSessionManager] = None,
        default_session_config: Optional[AWSSessionConfig] = None,
    ) -> None:
        self.session_manager = session_manager or AWSSessionManager(default_session_config)

    def create_client(
        self,
        service_name: str,
        *,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
        session_config: Optional[AWSSessionConfig] = None,
        region_name: Optional[str] = None,
        **client_kwargs: Any,
    ) -> Any:
        """
        Create an AWS service client.
        
        Args:
            service_name: AWS service name (e.g., 'ec2', 's3', 'sts')
            assume_role_config: Optional role to assume
            session_config: Session configuration overrides
            region_name: AWS region override
            **client_kwargs: Additional client configuration
            
        Returns:
            Configured AWS service client
            
        Raises:
            AWSIntegrationError: If client creation fails
        """
        try:
            # Get configured session
            session = self.session_manager.get_session(
                assume_role_config=assume_role_config,
                session_config=session_config,
            )
            
            # Prepare client configuration
            config = self.session_manager._get_boto_config(service_name, session_config)
            
            # Override region if specified
            if region_name:
                config = config.merge(Config(region_name=region_name))
            
            # Create client
            client = session.client(
                service_name,
                config=config,
                **client_kwargs,
            )
            
            logger.debug("Created %s client in region %s", service_name, config.region_name)
            
            return client
            
        except Exception as exc:
            raise AWSIntegrationError(
                f"Failed to create {service_name} client: {exc}",
                service=service_name,
                operation="create_client",
            ) from exc

    def create_resource(
        self,
        service_name: str,
        *,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
        session_config: Optional[AWSSessionConfig] = None,
        region_name: Optional[str] = None,
        **resource_kwargs: Any,
    ) -> Any:
        """
        Create an AWS service resource.
        
        Args:
            service_name: AWS service name (e.g., 'ec2', 's3')
            assume_role_config: Optional role to assume
            session_config: Session configuration overrides
            region_name: AWS region override
            **resource_kwargs: Additional resource configuration
            
        Returns:
            Configured AWS service resource
            
        Raises:
            AWSIntegrationError: If resource creation fails
        """
        try:
            # Get configured session
            session = self.session_manager.get_session(
                assume_role_config=assume_role_config,
                session_config=session_config,
            )
            
            # Prepare configuration
            config = self.session_manager._get_boto_config(service_name, session_config)
            
            # Override region if specified
            if region_name:
                config = config.merge(Config(region_name=region_name))
            
            # Create resource
            resource = session.resource(
                service_name,
                config=config,
                **resource_kwargs,
            )
            
            logger.debug("Created %s resource in region %s", service_name, config.region_name)
            
            return resource
            
        except Exception as exc:
            raise AWSIntegrationError(
                f"Failed to create {service_name} resource: {exc}",
                service=service_name,
                operation="create_resource",
            ) from exc

    @staticmethod
    def handle_client_error(
        exc: ClientError,
        *,
        service: Optional[str] = None,
        operation: Optional[str] = None,
        default_message: str = "AWS operation failed",
    ) -> None:
        """
        Handle and re-raise AWS ClientError with appropriate exception type.
        
        Args:
            exc: The ClientError to handle
            service: AWS service name
            operation: Operation that failed
            default_message: Default error message
            
        Raises:
            Appropriate AWSIntegrationError subclass
        """
        error = exc.response.get("Error", {})
        error_code = error.get("Code", "Unknown")
        error_message = error.get("Message", str(exc))
        
        # Map common AWS error codes to exception types
        if error_code in [
            "AccessDenied",
            "Forbidden",
            "UnauthorizedOperation",
            "InvalidUserID.NotFound",
            "TokenRefreshRequired",
        ]:
            raise AWSPermissionError(
                f"{default_message}: {error_message}",
                service=service,
                operation=operation,
                aws_error_code=error_code,
                aws_error_details=error,
            ) from exc
            
        elif error_code in [
            "ResourceNotFound",
            "NoSuchBucket",
            "NoSuchKey",
            "InvalidInstanceID.NotFound",
            "InvalidGroupId.NotFound",
        ]:
            raise AWSResourceNotFoundError(
                f"{default_message}: {error_message}",
                service=service,
                operation=operation,
                aws_error_code=error_code,
                aws_error_details=error,
            ) from exc
            
        elif error_code in [
            "Throttling",
            "ThrottlingException",
            "RequestLimitExceeded",
            "ServiceUnavailable",
            "InternalServerError",
        ]:
            raise AWSServiceUnavailableError(
                f"{default_message}: {error_message}",
                service=service,
                operation=operation,
                aws_error_code=error_code,
                aws_error_details=error,
            ) from exc
            
        else:
            # Generic AWS error
            raise AWSIntegrationError(
                f"{default_message}: {error_message}",
                service=service,
                operation=operation,
                aws_error_code=error_code,
                aws_error_details=error,
            ) from exc

    @staticmethod
    def handle_boto_error(
        exc: BotoCoreError,
        *,
        service: Optional[str] = None,
        operation: Optional[str] = None,
        default_message: str = "AWS operation failed",
    ) -> None:
        """
        Handle and re-raise BotoCoreError.
        
        Args:
            exc: The BotoCoreError to handle
            service: AWS service name
            operation: Operation that failed
            default_message: Default error message
            
        Raises:
            AWSIntegrationError
        """
        raise AWSIntegrationError(
            f"{default_message}: {exc}",
            service=service,
            operation=operation,
        ) from exc

    def validate_client_credentials(
        self,
        service_name: str = "sts",
        *,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
    ) -> dict:
        """
        Validate client credentials by making a test API call.
        
        Args:
            service_name: Service to test (defaults to STS)
            assume_role_config: Optional role to assume for validation
            
        Returns:
            Dict with validation results
            
        Raises:
            AWSIntegrationError: If validation fails
        """
        if service_name == "sts":
            return self.session_manager.validate_credentials(assume_role_config)
        
        # For other services, try to create client and make a simple call
        try:
            client = self.create_client(
                service_name,
                assume_role_config=assume_role_config,
            )
            
            # Make a service-specific test call
            if service_name == "ec2":
                response = client.describe_regions(MaxResults=1)
                return {"service": service_name, "regions": len(response.get("Regions", []))}
                
            elif service_name == "s3":
                response = client.list_buckets()
                return {"service": service_name, "buckets": len(response.get("Buckets", []))}
                
            else:
                return {"service": service_name, "status": "client_created"}
                
        except Exception as exc:
            raise AWSIntegrationError(
                f"Failed to validate {service_name} client credentials",
                service=service_name,
                operation="validate_credentials",
            ) from exc