"""
AWS integration configuration.
"""

from typing import Dict, Optional

from pydantic import BaseModel, Field


class AWSRetryConfig(BaseModel):
    """AWS retry configuration."""

    max_attempts: int = Field(default=3, ge=1, le=10)
    mode: str = Field(default="adaptive")  # standard, adaptive, legacy


class AWSTimeoutConfig(BaseModel):
    """AWS timeout configuration."""

    connect_timeout: float = Field(default=10.0, gt=0)
    read_timeout: float = Field(default=60.0, gt=0)


class AWSSessionConfig(BaseModel):
    """AWS session configuration."""

    region_name: Optional[str] = Field(default="us-east-1")
    retry_config: AWSRetryConfig = Field(default_factory=AWSRetryConfig)
    timeout_config: AWSTimeoutConfig = Field(default_factory=AWSTimeoutConfig)
    session_duration: int = Field(default=3600, ge=900, le=43200)  # 15 min to 12 hours


class AWSAssumeRoleConfig(BaseModel):
    """AWS assume role configuration."""

    role_arn: str = Field(min_length=1)
    role_session_name: str = Field(default="CloudNova-Session")
    external_id: Optional[str] = Field(default=None)
    duration_seconds: int = Field(default=3600, ge=900, le=43200)
    policy: Optional[str] = Field(default=None)  # JSON policy document


# Default AWS service configurations
DEFAULT_SERVICE_CONFIGS: Dict[str, Dict[str, any]] = {
    "sts": {
        "region_name": "us-east-1",  # STS is global but we use us-east-1
        "timeout_config": AWSTimeoutConfig(connect_timeout=5.0, read_timeout=30.0),
    },
    "ec2": {
        "timeout_config": AWSTimeoutConfig(connect_timeout=10.0, read_timeout=120.0),
    },
    "s3": {
        "timeout_config": AWSTimeoutConfig(connect_timeout=10.0, read_timeout=300.0),
    },
    "rds": {
        "timeout_config": AWSTimeoutConfig(connect_timeout=15.0, read_timeout=180.0),
    },
    "cloudwatch": {
        "timeout_config": AWSTimeoutConfig(connect_timeout=10.0, read_timeout=120.0),
    },
    "ce": {  # Cost Explorer
        "region_name": "us-east-1",  # Cost Explorer only available in us-east-1
        "timeout_config": AWSTimeoutConfig(connect_timeout=15.0, read_timeout=300.0),
    },
    "lambda": {
        "timeout_config": AWSTimeoutConfig(connect_timeout=10.0, read_timeout=120.0),
    },
}
