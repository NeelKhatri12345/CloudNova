"""
AWS account ORM model.
"""
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.cloud_resource import CloudResource
    from app.models.cost_record import CostRecord
    from app.models.recommendation import Recommendation
    from app.models.user import User
    from app.models.approval_request import ApprovalRequest
    from app.models.terraform_binding import TerraformBinding


class AWSAccount(BaseModel):
    __tablename__ = "aws_accounts"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    aws_account_id: Mapped[str] = mapped_column(String(12), index=True, nullable=False)
    account_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    role_arn: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    default_region: Mapped[str] = mapped_column(
        String(32),
        server_default="us-east-1",
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # --- relationships ---------------------------------------------------
    user: Mapped["User"] = relationship("User", back_populates="aws_accounts")
    cost_records: Mapped[List["CostRecord"]] = relationship(
        "CostRecord",
        back_populates="aws_account",
        cascade="all, delete-orphan",
    )
    recommendations: Mapped[List["Recommendation"]] = relationship(
        "Recommendation",
        back_populates="aws_account",
        cascade="all, delete-orphan",
    )
    approval_requests: Mapped[List["ApprovalRequest"]] = relationship(
        "ApprovalRequest",
        back_populates="aws_account",
        cascade="all, delete-orphan",
    )
    cloud_resources: Mapped[List["CloudResource"]] = relationship(
        "CloudResource",
        back_populates="aws_account",
        cascade="all, delete-orphan",
    )
    terraform_bindings: Mapped[List["TerraformBinding"]] = relationship(
        "TerraformBinding",
        back_populates="aws_account",
        cascade="all, delete-orphan",
    )
