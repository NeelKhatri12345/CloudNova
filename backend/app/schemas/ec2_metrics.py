"""
EC2 CloudWatch metrics schemas.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class EC2MetricRecord(BaseModel):
    """One normalized CloudWatch datapoint for an EC2 instance."""

    account_id: int = Field(description="Database ID of the AWS account.")
    resource_id: str = Field(description="EC2 instance ID.")
    region: str = Field(description="AWS region where metrics were fetched.")
    metric_name: str
    timestamp: datetime
    value: Optional[Decimal] = Field(
        default=None,
        description="Metric value. Null when CloudWatch returned no value for the point.",
    )
    unit: str
    statistic: str = Field(
        description="CloudWatch statistic used (e.g. Average, Sum).",
    )


class EC2MetricsResponse(BaseModel):
    """Normalized EC2 CloudWatch metrics for one instance and time window."""

    account_id: int
    aws_account_id: str
    resource_id: str
    region: str
    start_time: datetime
    end_time: datetime
    records: List[EC2MetricRecord] = Field(default_factory=list)
    metrics_requested: List[str] = Field(default_factory=list)
    metrics_with_data: List[str] = Field(
        default_factory=list,
        description="Metric names that returned at least one datapoint.",
    )
    metrics_without_data: List[str] = Field(
        default_factory=list,
        description="Metric names with no CloudWatch datapoints in the window.",
    )
