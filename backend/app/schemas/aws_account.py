"""
AWS account request/response schemas.
"""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class AWSAccountConnect(BaseModel):
    """Schema for connecting an AWS account."""

    role_arn: str = Field(
        min_length=1,
        max_length=2048,
        pattern=r"^arn:aws:iam::\d{12}:role/.+$",
        description="IAM role ARN to assume for account access",
        examples=["arn:aws:iam::123456789012:role/CloudNovaRole"],
    )
    region: str = Field(
        min_length=1,
        max_length=32,
        pattern=r"^[a-z0-9-]+$",
        default="us-east-1",
        description="Default AWS region for the account",
        examples=["us-east-1", "eu-west-1", "ap-southeast-1"],
    )


class AWSAccountResponse(BaseModel):
    """Schema for AWS account response."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="Database ID of the AWS account")
    aws_account_id: str = Field(description="12-digit AWS account ID")
    account_name: Optional[str] = Field(description="AWS account alias/name")
    role_arn: str = Field(description="IAM role ARN used for access")
    default_region: str = Field(description="Default AWS region")
    is_active: bool = Field(description="Whether the account is active")


class AWSAccountConnectResponse(BaseModel):
    """Schema for AWS account connection response."""

    account_id: str = Field(description="12-digit AWS account ID")
    alias: Optional[str] = Field(description="AWS account alias if available")
    region: str = Field(description="Default AWS region")
    status: str = Field(description="Connection status")
    message: Optional[str] = Field(description="Additional status message")


class AWSAccountListResponse(BaseModel):
    """Schema for listing AWS accounts."""

    accounts: list[AWSAccountResponse] = Field(description="List of AWS accounts")
    total: int = Field(description="Total number of accounts")
