"""
Base AWS service class with common functionality.
"""
from typing import Any, Optional

from botocore.exceptions import BotoCoreError, ClientError

from app.core.logging import get_logger
from app.integrations.aws.client_factory import AWSClientFactory
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import AWSIntegrationError

logger = get_logger(__name__)


class BaseAWSService:
    """Base class for AWS service integrations."""

    def __init__(
        self,
        client_factory: AWSClientFactory,
        *,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
        session_config: Optional[AWSSessionConfig] = None,
    ) -> None:
        self.client_factory = client_factory
        self.assume_role_config = assume_role_config
        self.session_config = session_config
        self._clients = {}  # Cache for clients

    def _get_client(
        self,
        service_name: str,
        region_name: Optional[str] = None,
        **client_kwargs: Any,
    ) -> Any:
        """Get or create a cached client for the service."""
        cache_key = f"{service_name}:{region_name or 'default'}"
        
        if cache_key not in self._clients:
            self._clients[cache_key] = self.client_factory.create_client(
                service_name,
                assume_role_config=self.assume_role_config,
                session_config=self.session_config,
                region_name=region_name,
                **client_kwargs,
            )
            
        return self._clients[cache_key]

    def _execute_with_error_handling(
        self,
        operation_func,
        *,
        service: Optional[str] = None,
        operation: Optional[str] = None,
        default_message: str = "AWS operation failed",
    ) -> Any:
        """
        Execute AWS operation with standardized error handling.
        
        Args:
            operation_func: Function to execute
            service: AWS service name for error context
            operation: Operation name for error context
            default_message: Default error message
            
        Returns:
            Result of operation_func
            
        Raises:
            AWSIntegrationError: If operation fails
        """
        try:
            result = operation_func()
            logger.debug("AWS operation succeeded: %s.%s", service, operation)
            return result
            
        except ClientError as exc:
            logger.error(
                "AWS ClientError in %s.%s: %s",
                service,
                operation,
                exc.response.get("Error", {}).get("Message", str(exc)),
            )
            self.client_factory.handle_client_error(
                exc,
                service=service,
                operation=operation,
                default_message=default_message,
            )
            
        except BotoCoreError as exc:
            logger.error("AWS BotoCoreError in %s.%s: %s", service, operation, exc)
            self.client_factory.handle_boto_error(
                exc,
                service=service,
                operation=operation,
                default_message=default_message,
            )
            
        except Exception as exc:
            logger.error("Unexpected error in %s.%s: %s", service, operation, exc)
            raise AWSIntegrationError(
                f"{default_message}: {exc}",
                service=service,
                operation=operation,
            ) from exc

    def clear_client_cache(self) -> None:
        """Clear cached clients (useful when credentials change)."""
        self._clients.clear()
        logger.debug("Cleared AWS client cache for %s", self.__class__.__name__)