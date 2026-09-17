"""
Pydantic schemas for approvals and audit logs.
"""
from decimal import Decimal
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import ApprovalExecutionMode, ApprovalStatus, AuditAction, IacRemediationRunStatus
from app.schemas.base import BaseResponseSchema, BaseSchema


class ApprovalRequestCreate(BaseModel):
    aws_account_id: int = Field(..., ge=1)
    rule_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Stable rule identifier (e.g., ebs_gp2_to_gp3). Lowercase letters, digits, underscores only.",
    )
    resource_id: str = Field(
        ...,
        min_length=1,
        max_length=512,
        description="AWS Resource ID being targeted",
    )
    resource_type: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Resource type (e.g., ec2:instance)",
    )
    region: str = Field(
        ...,
        min_length=1,
        max_length=32,
        description="AWS region",
    )
    estimated_savings: Optional[Decimal] = Field(
        None,
        ge=0,
        description="Estimated monthly savings (must be non-negative if provided)",
    )
    currency: str = Field(
        "USD",
        min_length=3,
        max_length=3,
        description="3-letter ISO 4217 currency code",
    )
    evidence: Dict[str, Any] = Field(
        default_factory=dict,
        description="Metadata supporting the finding",
    )
    execution_mode: ApprovalExecutionMode = Field(
        default=ApprovalExecutionMode.DIRECT_AWS,
        description="direct_aws (default) or terraform_iac for supported rules only",
    )

    @field_validator("rule_id")
    @classmethod
    def rule_id_format(cls, v: str) -> str:
        import re
        if not re.match(r"^[a-z0-9_]+$", v):
            raise ValueError(
                "rule_id must contain only lowercase letters, digits, and underscores"
            )
        return v

    @field_validator("currency")
    @classmethod
    def currency_uppercase(cls, v: str) -> str:
        return v.upper()

    @model_validator(mode="after")
    def validate_execution_mode_for_rule(self) -> "ApprovalRequestCreate":
        from app.services.approval_execution import validate_execution_mode_for_rule

        validate_execution_mode_for_rule(self.execution_mode, self.rule_id)
        return self


class ApprovalRequestReject(BaseModel):
    reason: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Reason for rejection (required, max 1000 characters)",
    )

    @field_validator("reason")
    @classmethod
    def reason_not_whitespace(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Rejection reason cannot be blank or whitespace-only")
        return v.strip()


class ApprovalRemediationRunSummary(BaseModel):
    """Linked IaC remediation run (no infrastructure secrets)."""

    id: int
    status: IacRemediationRunStatus


class UserMinResponse(BaseSchema):
    id: int
    username: str
    email: str


class ApprovalRequestResponse(BaseResponseSchema):
    aws_account_id: int
    requester_id: Optional[int] = None
    approver_id: Optional[int] = None
    rule_id: str
    resource_id: str
    resource_type: str
    region: str
    estimated_savings: Optional[Decimal] = None
    currency: str
    evidence: Dict[str, Any]
    status: ApprovalStatus
    execution_mode: ApprovalExecutionMode = ApprovalExecutionMode.DIRECT_AWS
    iac_remediation_run: Optional[ApprovalRemediationRunSummary] = None
    rejection_reason: Optional[str] = None
    execution_result: Optional[Dict[str, Any]] = None
    approved_at: Optional[datetime] = None
    rejected_at: Optional[datetime] = None

    requester: Optional[UserMinResponse] = None
    approver: Optional[UserMinResponse] = None


class ApprovalRequestListResponse(BaseModel):
    requests: List[ApprovalRequestResponse]
    total: int


class AuditLogResponse(BaseResponseSchema):
    user_id: Optional[int] = None
    action: AuditAction
    target_type: str
    target_id: Optional[int] = None
    details: Dict[str, Any]
    user: Optional[UserMinResponse] = None


class AuditLogListResponse(BaseModel):
    logs: List[AuditLogResponse]
    total: int
