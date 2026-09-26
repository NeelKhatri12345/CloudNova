"""
CloudResource ORM model – single unified table for every discovered AWS resource.

Replaces the five service-specific resource tables (ec2_resources, rds_resources,
s3_buckets, lambda_resources, ebs_volumes) and the previous inventory_items table.
"""

from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.aws_account import AWSAccount


class CloudResource(BaseModel):
    """Unified representation of any AWS resource discovered during inventory sync."""

    __tablename__ = "cloud_resources"

    # ------------------------------------------------------------------
    # Foreign key to the owning AWS account record
    # ------------------------------------------------------------------
    aws_account_db_id: Mapped[int] = mapped_column(
        ForeignKey("aws_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # ------------------------------------------------------------------
    # AWS identity fields
    # ------------------------------------------------------------------
    # Denormalised 12-digit AWS account ID (avoids joins in queries)
    aws_account_id: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        index=True,
    )
    # AWS resource identifier (e.g. instance-id, function name, bucket name)
    resource_id: Mapped[str] = mapped_column(String(512), nullable=False)
    # Fine-grained resource type (e.g. "ec2:instance", "s3:bucket")
    resource_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    # Top-level AWS service name (e.g. "ec2", "s3", "lambda")
    service: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    # ------------------------------------------------------------------
    # Common descriptive fields
    # ------------------------------------------------------------------
    region: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    status: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Full ARN (best-effort; not all AWS APIs return ARNs directly)
    arn: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)

    # ------------------------------------------------------------------
    # JSON payload fields
    # ------------------------------------------------------------------
    tags: Mapped[Dict[str, Any]] = mapped_column(
        JSONB,
        server_default="{}",
        nullable=False,
    )
    # Service-specific attributes (instance_type, engine, runtime, etc.)
    resource_metadata: Mapped[Dict[str, Any]] = mapped_column(
        JSONB,
        server_default="{}",
        nullable=False,
    )

    # ------------------------------------------------------------------
    # Temporal fields
    # ------------------------------------------------------------------
    # When this resource was first/last discovered by the collector
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    # updated_at is inherited from TimestampMixin via BaseModel

    # ------------------------------------------------------------------
    # Relationships
    # ------------------------------------------------------------------
    aws_account: Mapped["AWSAccount"] = relationship(
        "AWSAccount",
        back_populates="cloud_resources",
        lazy="selectin",
    )

    # ------------------------------------------------------------------
    # Constraints & indexes
    # ------------------------------------------------------------------
    __table_args__ = (
        Index(
            "uq_cloud_resource_account_resource_type",
            "aws_account_db_id",
            "resource_id",
            "resource_type",
            unique=True,
        ),
    )
