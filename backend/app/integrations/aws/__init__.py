"""
AWS integrations package - centralized AWS services with STS AssumeRole.
"""

from app.integrations.aws.client_factory import AWSClientFactory
from app.integrations.aws.config import (
    AWSAssumeRoleConfig,
    AWSRetryConfig,
    AWSSessionConfig,
    AWSTimeoutConfig,
)
from app.integrations.aws.exceptions import (
    AWSAssumeRoleError,
    AWSConfigurationError,
    AWSCredentialsError,
    AWSIntegrationError,
    AWSPermissionError,
    AWSResourceNotFoundError,
    AWSServiceUnavailableError,
)
from app.integrations.aws.services import CostExplorerService, EC2Service, IAMService, STSService
from app.integrations.aws.session_manager import AWSSessionManager

__all__ = [
    # Core classes
    "AWSSessionManager",
    "AWSClientFactory",
    # Configuration
    "AWSSessionConfig",
    "AWSAssumeRoleConfig",
    "AWSRetryConfig",
    "AWSTimeoutConfig",
    # Services
    "STSService",
    "EC2Service",
    "CostExplorerService",
    "IAMService",
    # Exceptions
    "AWSIntegrationError",
    "AWSCredentialsError",
    "AWSPermissionError",
    "AWSResourceNotFoundError",
    "AWSServiceUnavailableError",
    "AWSAssumeRoleError",
    "AWSConfigurationError",
]
