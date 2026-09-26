"""
AWS integration exceptions.
"""

from typing import Any, Dict, Optional


class AWSIntegrationError(Exception):
    """Base exception for AWS integration errors."""

    def __init__(
        self,
        message: str,
        *,
        service: Optional[str] = None,
        operation: Optional[str] = None,
        aws_error_code: Optional[str] = None,
        aws_error_details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.service = service
        self.operation = operation
        self.aws_error_code = aws_error_code
        self.aws_error_details = aws_error_details or {}


class AWSCredentialsError(AWSIntegrationError):
    """AWS credentials or authentication error."""

    pass


class AWSPermissionError(AWSIntegrationError):
    """AWS permission or authorization error."""

    pass


class AWSResourceNotFoundError(AWSIntegrationError):
    """AWS resource not found error."""

    pass


class AWSServiceUnavailableError(AWSIntegrationError):
    """AWS service unavailable or throttling error."""

    pass


class AWSConfigurationError(AWSIntegrationError):
    """AWS configuration or setup error."""

    pass


class AWSAssumeRoleError(AWSCredentialsError):
    """Error assuming AWS IAM role."""

    pass
