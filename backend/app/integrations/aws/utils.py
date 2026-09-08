"""
AWS integration utilities.
"""
from typing import Optional

from app.integrations.aws.config import AWSAssumeRoleConfig
from app.models.aws_account import AWSAccount


def create_assume_role_config_from_account(
    aws_account: AWSAccount,
    *,
    external_id: Optional[str] = None,
    duration_seconds: int = 3600,
    session_name_suffix: str = "",
) -> Optional[AWSAssumeRoleConfig]:
    """
    Create AWSAssumeRoleConfig from an AWSAccount model.
    
    Args:
        aws_account: The AWS account model
        external_id: Optional external ID for assume role
        duration_seconds: Session duration in seconds
        session_name_suffix: Optional suffix for session name
        
    Returns:
        AWSAssumeRoleConfig if role_arn is present, None otherwise
    """
    if not aws_account.role_arn:
        return None
        
    session_name = f"CloudNova-{aws_account.aws_account_id}"
    if session_name_suffix:
        session_name += f"-{session_name_suffix}"
    
    return AWSAssumeRoleConfig(
        role_arn=aws_account.role_arn,
        role_session_name=session_name,
        external_id=external_id,
        duration_seconds=duration_seconds,
    )


def validate_aws_account_id(account_id: str) -> bool:
    """
    Validate AWS account ID format.
    
    Args:
        account_id: AWS account ID to validate
        
    Returns:
        True if valid format, False otherwise
    """
    return (
        len(account_id) == 12
        and account_id.isdigit()
    )


def validate_role_arn(role_arn: str) -> bool:
    """
    Basic validation of AWS IAM role ARN format.
    
    Args:
        role_arn: IAM role ARN to validate
        
    Returns:
        True if basic format is valid, False otherwise
    """
    if not role_arn:
        return False
        
    # Basic ARN format: arn:partition:service:region:account:resource
    parts = role_arn.split(":")
    
    return (
        len(parts) >= 6
        and parts[0] == "arn"
        and parts[2] == "iam"
        and parts[5].startswith("role/")
    )