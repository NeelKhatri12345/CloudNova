"""
SavingsMeasurement ORM model — realized savings for executed optimizations.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel
from app.models.enums import SavingsMeasurementBasis, SavingsMeasurementStatus

if TYPE_CHECKING:
    from app.models.approval_request import ApprovalRequest
    from app.models.aws_account import AWSAccount


class SavingsMeasurement(BaseModel):
    __tablename__ = "savings_measurements"
    __table_args__ = (
        UniqueConstraint(
            "approval_request_id",
            name="uq_savings_measurement_approval_request",
        ),
    )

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
    rule_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(512), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(128), nullable=False)
    service: Mapped[str] = mapped_column(String(64), nullable=False)
    region: Mapped[str] = mapped_column(String(32), nullable=False)
    execution_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    estimated_savings: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4),
        nullable=True,
    )
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    baseline_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    baseline_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    observation_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    observation_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    baseline_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    observation_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    realized_savings: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    realized_savings_monthly: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4),
        nullable=True,
    )
    measurement_basis: Mapped[SavingsMeasurementBasis] = mapped_column(
        Enum(SavingsMeasurementBasis, name="savings_measurement_basis", native_enum=False),
        default=SavingsMeasurementBasis.INSUFFICIENT_DATA,
        nullable=False,
    )
    measurement_status: Mapped[SavingsMeasurementStatus] = mapped_column(
        Enum(SavingsMeasurementStatus, name="savings_measurement_status", native_enum=False),
        default=SavingsMeasurementStatus.AWAITING_DATA,
        index=True,
        nullable=False,
    )
    details: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    measured_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    approval_request: Mapped["ApprovalRequest"] = relationship(
        "ApprovalRequest",
        back_populates="savings_measurement",
    )
    aws_account: Mapped["AWSAccount"] = relationship("AWSAccount")
