"""
TerraformResourceIndexEntry — sanitized AWS resource ↔ Terraform address mapping.

Derived from Terraform state. Never stores full state or sensitive attributes.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.terraform_binding import TerraformBinding


class TerraformResourceIndexEntry(BaseModel):
    __tablename__ = "terraform_resource_index"
    __table_args__ = (
        UniqueConstraint(
            "terraform_binding_id",
            "terraform_address",
            name="uq_tf_index_binding_address",
        ),
        Index(
            "ix_tf_index_account_resource",
            "aws_account_id",
            "aws_resource_id",
            "cloud_resource_type",
        ),
    )

    terraform_binding_id: Mapped[int] = mapped_column(
        ForeignKey("terraform_bindings.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    aws_account_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    terraform_resource_type: Mapped[str] = mapped_column(String(128), nullable=False)
    terraform_address: Mapped[str] = mapped_column(String(1024), nullable=False)
    aws_resource_id: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    cloud_resource_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    workspace_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(32), server_default="state", nullable=False)

    terraform_binding: Mapped["TerraformBinding"] = relationship(
        "TerraformBinding",
        back_populates="index_entries",
    )
