"""
Terraform/IaC foundation schemas.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    TerraformIndexStatus,
    TerraformManagementStatus,
    TerraformStateBackendType,
)
from app.schemas.base import BaseResponseSchema


class TerraformBindingCreate(BaseModel):
    aws_account_id: int = Field(..., ge=1)
    name: str = Field(..., min_length=1, max_length=128)
    repository_identifier: Optional[str] = Field(
        None,
        max_length=512,
        description="Future GitHub repository identifier (e.g. org/repo). Not connected in this phase.",
    )
    default_branch: str = Field("main", min_length=1, max_length=128)
    terraform_root_path: str = Field("", max_length=512)
    state_backend_type: TerraformStateBackendType = TerraformStateBackendType.S3
    state_s3_bucket: Optional[str] = Field(None, max_length=255)
    state_s3_key: Optional[str] = Field(None, max_length=1024)
    state_s3_region: Optional[str] = Field(None, max_length=32)
    state_role_arn: Optional[str] = Field(
        None,
        max_length=2048,
        description="Optional IAM role ARN for cross-account S3 state access.",
    )
    apply_role_arn: Optional[str] = Field(
        None,
        max_length=2048,
        description=(
            "IAM role ARN assumed via GitHub Actions OIDC to run terraform apply. "
            "Must be pre-configured with a trust policy for the GitHub OIDC provider."
        ),
    )
    workspace_name: Optional[str] = Field(None, max_length=255)
    github_installation_id: Optional[int] = Field(
        None,
        ge=1,
        description="GitHub App installation ID with read access to repository_identifier.",
    )
    is_enabled: bool = True

    @field_validator("state_backend_type")
    @classmethod
    def validate_backend(cls, value: TerraformStateBackendType) -> TerraformStateBackendType:
        if value != TerraformStateBackendType.S3:
            raise ValueError("Only S3 state backend is supported in this phase.")
        return value


class TerraformBindingUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=128)
    repository_identifier: Optional[str] = Field(None, max_length=512)
    default_branch: Optional[str] = Field(None, min_length=1, max_length=128)
    terraform_root_path: Optional[str] = Field(None, max_length=512)
    state_s3_bucket: Optional[str] = Field(None, max_length=255)
    state_s3_key: Optional[str] = Field(None, max_length=1024)
    state_s3_region: Optional[str] = Field(None, max_length=32)
    state_role_arn: Optional[str] = Field(None, max_length=2048)
    apply_role_arn: Optional[str] = Field(
        None,
        max_length=2048,
        description=(
            "IAM role ARN assumed via GitHub Actions OIDC to run terraform apply. "
            "Must be pre-configured in the customer AWS account with an OIDC trust policy."
        ),
    )
    workspace_name: Optional[str] = Field(None, max_length=255)
    github_installation_id: Optional[int] = Field(None, ge=1)
    is_enabled: Optional[bool] = None


class GitHubConnectionTestResponse(BaseModel):
    accessible: bool
    repository_identifier: Optional[str] = None
    default_branch: str
    terraform_root_path: str
    installation_id: Optional[int] = None
    file_count: int = 0
    reason_code: Optional[str] = None
    message: Optional[str] = None


class TerraformBindingResponse(BaseResponseSchema):
    model_config = ConfigDict(from_attributes=True)

    aws_account_id: int
    name: str
    is_enabled: bool
    repository_identifier: Optional[str]
    github_installation_id: Optional[int] = None
    default_branch: str
    terraform_root_path: str
    state_backend_type: TerraformStateBackendType
    state_s3_bucket: Optional[str]
    state_s3_key: Optional[str]
    state_s3_region: Optional[str]
    state_role_arn: Optional[str]
    apply_role_arn: Optional[str] = None
    workspace_name: Optional[str]
    index_status: TerraformIndexStatus
    last_indexed_at: Optional[datetime]
    index_error: Optional[str]
    indexed_resource_count: int
    github_connected: bool = Field(
        False,
        description="True when github_installation_id and repository_identifier are configured.",
    )


class TerraformBindingListResponse(BaseModel):
    bindings: List[TerraformBindingResponse]
    total: int


class TerraformResourceIndexEntryResponse(BaseResponseSchema):
    model_config = ConfigDict(from_attributes=True)

    terraform_binding_id: int
    aws_account_id: int
    terraform_resource_type: str
    terraform_address: str
    aws_resource_id: str
    cloud_resource_type: Optional[str]
    region: Optional[str]
    workspace_name: Optional[str]
    source: str


class TerraformIndexRefreshResponse(BaseModel):
    binding_id: int
    index_status: TerraformIndexStatus
    indexed_resource_count: int
    last_indexed_at: Optional[datetime]
    index_error: Optional[str]


class TerraformChangeGenerationRequest(BaseModel):
    aws_account_id: int = Field(..., ge=1)
    resource_id: str = Field(..., min_length=1, max_length=512)
    resource_type: str = Field(..., min_length=1, max_length=128)
    rule_id: str = Field(
        "ebs_gp2_to_gp3",
        min_length=1,
        max_length=64,
        description="Only ebs_gp2_to_gp3 is supported in Phase 2A.",
    )


class TerraformPlanValidationRequest(BaseModel):
    aws_account_id: int = Field(..., ge=1)
    resource_id: str = Field(..., min_length=1, max_length=512)
    resource_type: str = Field(..., min_length=1, max_length=128)
    rule_id: str = Field(
        "ebs_gp2_to_gp3",
        min_length=1,
        max_length=64,
        description="Only ebs_gp2_to_gp3 is supported in Phase 2B.",
    )


class TerraformPlanValidationResult(BaseModel):
    success: bool
    safe: bool
    status: str = Field(
        ...,
        description="safe | unsafe | no_op | unavailable | failed | timeout",
    )
    rule_id: str
    aws_resource_id: str
    resource_type: str
    reason_code: Optional[str] = None
    message: Optional[str] = None
    terraform_address: Optional[str] = None
    terraform_resource_type: Optional[str] = None
    binding_id: Optional[int] = None
    source_file_path: Optional[str] = None
    expected_change: Optional[Dict[str, str]] = None
    observed_action: Optional[List[str]] = None
    changed_attributes: List[str] = Field(default_factory=list)
    rejected_changes: List[str] = Field(default_factory=list)
    terraform_version: Optional[str] = None
    init_succeeded: bool = False
    plan_succeeded: bool = False
    validation_succeeded: bool = False
    generated_at: datetime
    duration_ms: Optional[int] = None


class TerraformChangeResult(BaseModel):
    success: bool
    rule_id: str
    aws_resource_id: str
    resource_type: str
    change_type: Optional[str] = Field(
        None,
        description="attribute_update | no_op | rejected | unavailable",
    )
    changed_attributes: List[str] = Field(default_factory=list)
    original_value: Optional[str] = None
    proposed_value: Optional[str] = None
    unified_diff: Optional[str] = None
    reason: Optional[str] = Field(
        None,
        description="Machine-readable reason when success is false or change is no_op.",
    )
    terraform_address: Optional[str] = None
    terraform_resource_type: Optional[str] = None
    binding_id: Optional[int] = None
    repository_identifier: Optional[str] = None
    source_file_path: Optional[str] = None
    generated_at: datetime
    patched_file_relative_path: Optional[str] = Field(
        default=None,
        exclude=True,
        description="Internal: patched file path for plan workspace (not exposed in API).",
    )
    patched_file_content: Optional[str] = Field(
        default=None,
        exclude=True,
        description="Internal: patched file content for plan workspace (not exposed in API).",
    )


class TerraformManagementStatusResponse(BaseModel):
    aws_account_id: int
    resource_id: str
    resource_type: str
    management_status: TerraformManagementStatus
    reason: Optional[str] = None
    terraform_binding_id: Optional[int] = None
    terraform_address: Optional[str] = None
    terraform_resource_type: Optional[str] = None
    repository_identifier: Optional[str] = None
    workspace_name: Optional[str] = None
    matches: List[TerraformResourceIndexEntryResponse] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
