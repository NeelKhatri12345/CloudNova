"""
Recommendation ORM model.
"""

from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel
from app.models.enums import RecommendationStatus

if TYPE_CHECKING:
    from app.models.aws_account import AWSAccount


class Recommendation(BaseModel):
    __tablename__ = "recommendations"

    aws_account_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    recommendation_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    estimated_savings: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    status: Mapped[RecommendationStatus] = mapped_column(
        Enum(RecommendationStatus, name="recommendation_status", native_enum=False),
        default=RecommendationStatus.OPEN,
        index=True,
        nullable=False,
    )
    resource_id: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    aws_account: Mapped["AWSAccount"] = relationship("AWSAccount", back_populates="recommendations")
