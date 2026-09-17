"""
Read-only Terraform state fetch from S3.

Never logs or persists state contents.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.integrations.aws.client_factory import AWSClientFactory
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.session_manager import AWSSessionManager
from app.models.terraform_binding import TerraformBinding

logger = get_logger(__name__)


class TerraformStateReadError(Exception):
    """Raised when Terraform state cannot be read from the configured backend."""


def _read_s3_state_sync(
    *,
    bucket: str,
    key: str,
    region: str,
    role_arn: Optional[str],
) -> Dict[str, Any]:
    session_manager = AWSSessionManager()
    client_factory = AWSClientFactory(session_manager)

    assume_role_config = None
    if role_arn:
        assume_role_config = AWSAssumeRoleConfig(
            role_arn=role_arn,
            role_session_name="CloudNova-TerraformStateRead",
            duration_seconds=900,
        )

    session_config = AWSSessionConfig(region_name=region)
    client = client_factory.create_client(
        "s3",
        assume_role_config=assume_role_config,
        session_config=session_config,
        region_name=region,
    )

    try:
        response = client.get_object(Bucket=bucket, Key=key)
        body = response["Body"].read()
    except Exception as exc:
        raise TerraformStateReadError(
            f"Failed to read Terraform state object from S3 (bucket={bucket})."
        ) from exc

    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TerraformStateReadError("Terraform state object is not valid JSON.") from exc


async def read_s3_terraform_state(
    binding: TerraformBinding,
    *,
    fallback_role_arn: Optional[str] = None,
) -> Dict[str, Any]:
    """Fetch and parse Terraform state JSON from the binding's S3 backend."""
    if not binding.state_s3_bucket or not binding.state_s3_key:
        raise TerraformStateReadError("S3 state bucket and key are required.")
    region = binding.state_s3_region or "us-east-1"
    role_arn = binding.state_role_arn or fallback_role_arn
    if not role_arn:
        raise TerraformStateReadError(
            "No IAM role available for Terraform state access. "
            "Configure state_role_arn or connect an AWS account role."
        )

    logger.info(
        "[terraform-state] reading state binding_id=%s bucket=%s key=%s",
        binding.id,
        binding.state_s3_bucket,
        binding.state_s3_key,
    )

    return await run_blocking(
        _read_s3_state_sync,
        bucket=binding.state_s3_bucket,
        key=binding.state_s3_key,
        region=region,
        role_arn=role_arn,
    )
