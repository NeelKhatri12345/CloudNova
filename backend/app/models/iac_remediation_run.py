"""
IacRemediationRun — technical IaC workflow associated with an approved optimization.

Does not replace ApprovalRequest. Phase 3B-1 creates runs only; no GitHub/Terraform mutation.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel
from app.models.enums import IacRemediationRunStatus

if TYPE_CHECKING:
    from app.models.approval_request import ApprovalRequest
    from app.models.aws_account import AWSAccount
    from app.models.terraform_binding import TerraformBinding
    from app.models.user import User


class IacRemediationRun(BaseModel):
    __tablename__ = "iac_remediation_runs"

    approval_request_id: Mapped[int] = mapped_column(
        ForeignKey("approval_requests.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    aws_account_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    terraform_binding_id: Mapped[int] = mapped_column(
        ForeignKey("terraform_bindings.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    initiated_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    status: Mapped[IacRemediationRunStatus] = mapped_column(
        Enum(IacRemediationRunStatus, name="iac_remediation_run_status", native_enum=False),
        default=IacRemediationRunStatus.GENERATING,
        index=True,
        nullable=False,
    )
    rule_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(512), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(128), nullable=False)
    terraform_address: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    terraform_resource_type: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    repository_identifier: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    default_branch: Mapped[str] = mapped_column(String(128), server_default="main", nullable=False)
    remediation_branch: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    pull_request_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pull_request_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    planned_commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    plan_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    plan_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    plan_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    awaiting_merge_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    merged_commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    applying_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    apply_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    apply_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    apply_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    apply_workflow_dispatched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    approval_request: Mapped["ApprovalRequest"] = relationship(
        "ApprovalRequest",
        back_populates="iac_remediation_run",
    )
    aws_account: Mapped["AWSAccount"] = relationship("AWSAccount")
    terraform_binding: Mapped["TerraformBinding"] = relationship("TerraformBinding")
    initiated_by_user: Mapped[Optional["User"]] = relationship("User")
