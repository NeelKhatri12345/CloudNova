"""
AWS session management with STS AssumeRole support.
"""
import time
from typing import Dict, Optional

import boto3
from botocore.config import Config
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    NoCredentialsError,
    TokenRetrievalError,
)

from app.core.logging import get_logger
from app.integrations.aws.config import (
    DEFAULT_SERVICE_CONFIGS,
    AWSAssumeRoleConfig,
    AWSSessionConfig,
)
from app.integrations.aws.exceptions import (
    AWSAssumeRoleError,
    AWSConfigurationError,
    AWSCredentialsError,
    AWSIntegrationError,
)

logger = get_logger(__name__)


class AWSSessionManager:
    """Manages AWS sessions with STS AssumeRole support and credential caching."""

    def __init__(self, default_config: Optional[AWSSessionConfig] = None) -> None:
        self.default_config = default_config or AWSSessionConfig()
        self._sessions: Dict[str, Dict[str, any]] = {}  # Cache for assumed role sessions
        
    def _create_base_session(
        self, 
        region_name: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: str = None,
        aws_session_token: Optional[str] = None,
    ) -> boto3.Session:
        """Create a base boto3 session."""
        try:
            return boto3.Session(
                region_name=region_name or self.default_config.region_name,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
                aws_session_token=aws_session_token,
            )
        except Exception as exc:
            raise AWSCredentialsError(
                "Failed to create AWS session",
                service="session",
                operation="create_session",
            ) from exc

    def _get_boto_config(
        self, 
        service_name: str,
        session_config: Optional[AWSSessionConfig] = None,
    ) -> Config:
        """Get botocore Config for a service."""
        config = session_config or self.default_config
        service_defaults = DEFAULT_SERVICE_CONFIGS.get(service_name, {})
        
        # Merge timeout configs
        timeout_config = service_defaults.get("timeout_config", config.timeout_config)
        
        return Config(
            region_name=service_defaults.get("region_name", config.region_name),
            retries={
                "max_attempts": config.retry_config.max_attempts,
                "mode": config.retry_config.mode,
            },
            connect_timeout=timeout_config.connect_timeout,
            read_timeout=timeout_config.read_timeout,
        )

    def _assume_role_with_sts(
        self,
        assume_role_config: AWSAssumeRoleConfig,
        base_session: Optional[boto3.Session] = None,
    ) -> Dict[str, str]:
        """Assume an IAM role using STS and return temporary credentials."""
        session = base_session or self._create_base_session()
        
        try:
            sts_client = session.client(
                "sts",
                config=self._get_boto_config("sts"),
            )
            
            assume_role_params = {
                "RoleArn": assume_role_config.role_arn,
                "RoleSessionName": assume_role_config.role_session_name,
                "DurationSeconds": assume_role_config.duration_seconds,
            }
            
            if assume_role_config.external_id:
                assume_role_params["ExternalId"] = assume_role_config.external_id
                
            if assume_role_config.policy:
                assume_role_params["Policy"] = assume_role_config.policy
            
            logger.debug(
                "Assuming role %s with session name %s",
                assume_role_config.role_arn,
                assume_role_config.role_session_name,
            )
            
            response = sts_client.assume_role(**assume_role_params)
            
            credentials = response["Credentials"]
            
            return {
                "access_key": credentials["AccessKeyId"],
                "secret_key": credentials["SecretAccessKey"],
                "session_token": credentials["SessionToken"],
                "expiration": int(credentials["Expiration"].timestamp()),
                "role_arn": assume_role_config.role_arn,
            }
            
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "Unknown")
            error_message = exc.response.get("Error", {}).get("Message", str(exc))
            
            raise AWSAssumeRoleError(
                f"Failed to assume role {assume_role_config.role_arn}: {error_message}",
                service="sts",
                operation="assume_role",
                aws_error_code=error_code,
                aws_error_details=exc.response.get("Error", {}),
            ) from exc
            
        except (BotoCoreError, NoCredentialsError, TokenRetrievalError) as exc:
            raise AWSAssumeRoleError(
                f"AWS credentials error while assuming role {assume_role_config.role_arn}: {exc}",
                service="sts",
                operation="assume_role",
            ) from exc

    def _is_session_expired(self, session_data: Dict[str, any]) -> bool:
        """Check if cached session credentials are expired."""
        expiration = session_data.get("expiration", 0)
        # Add 5-minute buffer before expiration
        buffer_time = 300
        return time.time() >= (expiration - buffer_time)

    def _get_session_cache_key(self, assume_role_config: AWSAssumeRoleConfig) -> str:
        """Generate a cache key for the session."""
        key_parts = [
            assume_role_config.role_arn,
            assume_role_config.role_session_name,
            str(assume_role_config.duration_seconds),
        ]
        
        if assume_role_config.external_id:
            key_parts.append(assume_role_config.external_id)
            
        return ":".join(key_parts)

    def get_session(
        self,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
        session_config: Optional[AWSSessionConfig] = None,
        force_refresh: bool = False,
    ) -> boto3.Session:
        """
        Get AWS session, optionally with assumed role.
        
        Args:
            assume_role_config: Configuration for role assumption
            session_config: Session configuration overrides
            force_refresh: Force refresh of cached credentials
            
        Returns:
            Configured boto3 Session
            
        Raises:
            AWSAssumeRoleError: If role assumption fails
            AWSCredentialsError: If credential configuration fails
        """
        if assume_role_config is None:
            # Return base session without role assumption
            return self._create_base_session(
                region_name=(session_config or self.default_config).region_name
            )
            
        # Handle assumed role session with caching
        cache_key = self._get_session_cache_key(assume_role_config)
        
        # Check if we have valid cached credentials
        if (
            not force_refresh
            and cache_key in self._sessions
            and not self._is_session_expired(self._sessions[cache_key])
        ):
            logger.debug("Using cached credentials for role %s", assume_role_config.role_arn)
            cached_creds = self._sessions[cache_key]
            return self._create_base_session(
                region_name=(session_config or self.default_config).region_name,
                aws_access_key_id=cached_creds["access_key"],
                aws_secret_access_key=cached_creds["secret_key"],
                aws_session_token=cached_creds["session_token"],
            )
        
        # Assume role and cache credentials
        logger.info("Assuming role %s", assume_role_config.role_arn)
        credentials = self._assume_role_with_sts(assume_role_config)
        self._sessions[cache_key] = credentials
        
        return self._create_base_session(
            region_name=(session_config or self.default_config).region_name,
            aws_access_key_id=credentials["access_key"],
            aws_secret_access_key=credentials["secret_key"],
            aws_session_token=credentials["session_token"],
        )

    def clear_cached_sessions(self, role_arn: Optional[str] = None) -> None:
        """
        Clear cached sessions.
        
        Args:
            role_arn: If provided, only clear sessions for this role.
                     If None, clear all cached sessions.
        """
        if role_arn is None:
            logger.info("Clearing all cached AWS sessions")
            self._sessions.clear()
        else:
            # Clear sessions matching the role ARN
            keys_to_remove = [
                key for key, session_data in self._sessions.items()
                if session_data.get("role_arn") == role_arn
            ]
            for key in keys_to_remove:
                del self._sessions[key]
            logger.info("Cleared cached sessions for role %s", role_arn)

    def validate_credentials(
        self,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
    ) -> Dict[str, str]:
        """
        Validate AWS credentials by making a test call to STS GetCallerIdentity.
        
        Args:
            assume_role_config: Optional role to assume for validation
            
        Returns:
            Dict with caller identity information
            
        Raises:
            AWSCredentialsError: If credentials are invalid
        """
        try:
            session = self.get_session(assume_role_config)
            sts_client = session.client("sts", config=self._get_boto_config("sts"))
            
            response = sts_client.get_caller_identity()
            
            return {
                "account": response.get("Account", ""),
                "user_id": response.get("UserId", ""),
                "arn": response.get("Arn", ""),
            }
            
        except Exception as exc:
            raise AWSCredentialsError(
                "Failed to validate AWS credentials",
                service="sts",
                operation="get_caller_identity",
            ) from exc