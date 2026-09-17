"""
Build subprocess environment variables for Terraform AWS provider (temporary creds).
"""
from __future__ import annotations

import os
from typing import Dict, Optional

from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.session_manager import AWSSessionManager
from app.models.aws_account import AWSAccount


def build_terraform_aws_env(
    account: AWSAccount,
    *,
    session_manager: Optional[AWSSessionManager] = None,
) -> Dict[str, str]:
    """
    Return a copy of the process environment with temporary AWS credentials.

    Credentials are never logged or persisted by this helper.
    """
    env = dict(os.environ)
    if not account.role_arn:
        return env

    manager = session_manager or AWSSessionManager()
    assume = AWSAssumeRoleConfig(
        role_arn=account.role_arn,
        role_session_name=f"cloudnova-tf-plan-{account.id}",
        duration_seconds=900,
    )
    session = manager.get_session(
        assume_role_config=assume,
        session_config=AWSSessionConfig(region_name=account.default_region),
    )
    frozen = session.get_credentials()
    if frozen is None:
        return env
    creds = frozen.get_frozen_credentials()
    env["AWS_ACCESS_KEY_ID"] = creds.access_key
    env["AWS_SECRET_ACCESS_KEY"] = creds.secret_key
    if creds.token:
        env["AWS_SESSION_TOKEN"] = creds.token
    if account.default_region:
        env.setdefault("AWS_DEFAULT_REGION", account.default_region)
        env.setdefault("AWS_REGION", account.default_region)
    return env
