"""
ApprovalRequest ORM model.
"""
from decimal import Decimal
from typing import TYPE_CHECKING, Optional, Any, Dict
from datetime import datetime

from sqlalchemy import Enum, ForeignKey, Numeric, String, Text, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel
from app.models.enums import ApprovalExecutionMode, ApprovalStatus

if TYPE_CHECKING:
    from app.models.aws_account import AWSAccount
    from app.models.iac_remediation_run import IacRemediationRun
    from app.models.savings_measurement import SavingsMeasurement
    from app.models.user import User


class ApprovalRequest(BaseModel):
    __tablename__ = "approval_requests"

    aws_account_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    requester_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approver_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    rule_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(512), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(128), nullable=False)
    region: Mapped[str] = mapped_column(String(32), nullable=False)
    estimated_savings: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    evidence: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(ApprovalStatus, name="approval_status", native_enum=False),
        default=ApprovalStatus.PENDING,
        index=True,
        nullable=False,
    )
    execution_mode: Mapped[ApprovalExecutionMode] = mapped_column(
        Enum(
            ApprovalExecutionMode,
            name="approval_execution_mode",
            native_enum=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        default=ApprovalExecutionMode.DIRECT_AWS,
        server_default=ApprovalExecutionMode.DIRECT_AWS.value,
        nullable=False,
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    execution_result: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    aws_account: Mapped["AWSAccount"] = relationship("AWSAccount", back_populates="approval_requests")
    requester: Mapped[Optional["User"]] = relationship("User", foreign_keys=[requester_id])
    approver: Mapped[Optional["User"]] = relationship("User", foreign_keys=[approver_id])
    savings_measurement: Mapped[Optional["SavingsMeasurement"]] = relationship(
        "SavingsMeasurement",
        back_populates="approval_request",
        uselist=False,
    )
    iac_remediation_run: Mapped[Optional["IacRemediationRun"]] = relationship(
        "IacRemediationRun",
        back_populates="approval_request",
        uselist=False,
    )
