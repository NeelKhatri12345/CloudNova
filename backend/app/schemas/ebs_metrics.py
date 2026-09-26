"""
EBS CloudWatch metrics schemas.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class EBSMetricRecord(BaseModel):
    """One normalized CloudWatch datapoint for an EBS volume."""

    account_id: int = Field(description="Database ID of the AWS account.")
    resource_id: str = Field(description="EBS volume ID.")
    resource_type: str = Field(default="ebs:volume")
    region: str = Field(description="AWS region where metrics were fetched.")
    metric_name: str
    timestamp: datetime
    value: Optional[Decimal] = Field(
        default=None,
        description="Metric value. Null when CloudWatch returned no value for the point.",
    )
    unit: str
    statistic: str = Field(
        description="CloudWatch statistic used (e.g. Sum).",
    )


class EBSMetricsResponse(BaseModel):
    """Normalized EBS CloudWatch metrics for one volume and time window."""

    account_id: int
    aws_account_id: str
    resource_id: str
    resource_type: str
    region: str
    start_time: datetime
    end_time: datetime
    records: List[EBSMetricRecord] = Field(default_factory=list)
    metrics_requested: List[str] = Field(default_factory=list)
    metrics_with_data: List[str] = Field(default_factory=list)
    metrics_without_data: List[str] = Field(default_factory=list)
