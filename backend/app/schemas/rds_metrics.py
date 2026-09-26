"""
RDS / Aurora CloudWatch metrics schemas.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class RDSMetricRecord(BaseModel):
    """One normalized CloudWatch datapoint for an RDS or Aurora resource."""

    account_id: int = Field(description="Database ID of the AWS account.")
    resource_id: str = Field(description="RDS DB instance or Aurora cluster identifier.")
    resource_type: str = Field(description="Inventory resource type (rds:instance or rds:cluster).")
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


class RDSMetricsResponse(BaseModel):
    """Normalized RDS/Aurora CloudWatch metrics for one resource and time window."""

    account_id: int
    aws_account_id: str
    resource_id: str
    resource_type: str
    region: str
    start_time: datetime
    end_time: datetime
    records: List[RDSMetricRecord] = Field(default_factory=list)
    metrics_requested: List[str] = Field(default_factory=list)
    metrics_with_data: List[str] = Field(default_factory=list)
    metrics_without_data: List[str] = Field(default_factory=list)
