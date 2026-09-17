"""Schemas for IaC remediation runs."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.models.enums import IacRemediationRunStatus
from app.schemas.base import BaseResponseSchema


class IacRemediationRunCreateRequest(BaseModel):
    """Only the approval anchor is accepted from the client."""

    approval_request_id: int = Field(..., ge=1)


class IacRemediationRunResponse(BaseResponseSchema):
    approval_request_id: int
    aws_account_id: int
    terraform_binding_id: int
    initiated_by_user_id: Optional[int] = None
    status: IacRemediationRunStatus
    rule_id: str
    resource_id: str
    resource_type: str
    terraform_address: Optional[str] = None
    terraform_resource_type: Optional[str] = None
    repository_identifier: Optional[str] = None
    default_branch: str
    remediation_branch: Optional[str] = None
    pull_request_number: Optional[int] = None
    pull_request_url: Optional[str] = None
    commit_sha: Optional[str] = None
    planned_commit_sha: Optional[str] = None
    plan_summary: Optional[str] = None
    plan_started_at: Optional[datetime] = None
    plan_completed_at: Optional[datetime] = None
    awaiting_merge_at: Optional[datetime] = None
    merged_commit_sha: Optional[str] = None
    applying_at: Optional[datetime] = None
    apply_started_at: Optional[datetime] = None
    apply_completed_at: Optional[datetime] = None
    applied_commit_sha: Optional[str] = None
    apply_summary: Optional[str] = None
    apply_workflow_dispatched_at: Optional[datetime] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class IacRemediationApplyResultRequest(BaseModel):
    success: bool
    summary: Optional[str] = None
    applied_commit_sha: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class IacRemediationApplyExecutionContextResponse(BaseModel):
    """Trusted apply metadata for GitHub Actions (no secrets)."""

    remediation_run_id: int
    repository_identifier: str
    apply_role_arn: str
    aws_region: str
    terraform_root_path: str
    rule_id: str
    terraform_address: str
    merged_commit_sha: str


class IacRemediationRunListResponse(BaseModel):
    runs: List[IacRemediationRunResponse]
    total: int
