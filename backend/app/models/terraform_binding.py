"""
TerraformBinding — links an AWS account to a Terraform repository/state configuration.

Stores metadata only. Never stores state contents, tokens, or secrets.
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel
from app.models.enums import TerraformIndexStatus, TerraformStateBackendType

if TYPE_CHECKING:
    from app.models.aws_account import AWSAccount
    from app.models.terraform_resource_index import TerraformResourceIndexEntry


class TerraformBinding(BaseModel):
    __tablename__ = "terraform_bindings"
    __table_args__ = (
        UniqueConstraint(
            "aws_account_id",
            "name",
            name="uq_terraform_binding_account_name",
        ),
    )

    aws_account_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    repository_identifier: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    github_installation_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    default_branch: Mapped[str] = mapped_column(
        String(128), server_default="main", nullable=False,
    )
    terraform_root_path: Mapped[str] = mapped_column(
        String(512), server_default="", nullable=False,
    )

    state_backend_type: Mapped[TerraformStateBackendType] = mapped_column(
        Enum(TerraformStateBackendType, name="terraform_state_backend_type", native_enum=False),
        default=TerraformStateBackendType.S3,
        nullable=False,
    )
    state_s3_bucket: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    state_s3_key: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    state_s3_region: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    # Optional cross-account role for state bucket access (reference only).
    state_role_arn: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # IAM role ARN assumed via GitHub Actions OIDC for Terraform apply execution.
    # Must have permissions to manage the bound resources and read/write state.
    apply_role_arn: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    workspace_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    index_status: Mapped[TerraformIndexStatus] = mapped_column(
        Enum(TerraformIndexStatus, name="terraform_index_status", native_enum=False),
        default=TerraformIndexStatus.IDLE,
        nullable=False,
    )
    last_indexed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    index_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    indexed_resource_count: Mapped[int] = mapped_column(default=0, nullable=False)

    aws_account: Mapped["AWSAccount"] = relationship(
        "AWSAccount",
        back_populates="terraform_bindings",
    )
    index_entries: Mapped[List["TerraformResourceIndexEntry"]] = relationship(
        "TerraformResourceIndexEntry",
        back_populates="terraform_binding",
        cascade="all, delete-orphan",
    )
