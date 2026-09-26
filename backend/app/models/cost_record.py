"""
Cost record ORM model.
"""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import Date, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel
from app.models.enums import CostGranularity

if TYPE_CHECKING:
    from app.models.aws_account import AWSAccount


class CostRecord(BaseModel):
    __tablename__ = "cost_records"
    __table_args__ = (
        UniqueConstraint(
            "aws_account_id",
            "service_name",
            "usage_date",
            "region",
            "granularity",
            name="uq_cost_record_account_service_date_region_granularity",
        ),
    )

    aws_account_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    service_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    region: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    usage_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    granularity: Mapped[CostGranularity] = mapped_column(
        Enum(CostGranularity, name="cost_granularity", native_enum=False),
        nullable=False,
    )
    extra_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    aws_account: Mapped["AWSAccount"] = relationship("AWSAccount", back_populates="cost_records")
