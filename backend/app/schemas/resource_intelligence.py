"""
Resource intelligence schemas — normalized optimization input.

Combines inventory, cost correlation, and CloudWatch metrics into a single
record shape suitable for a future Optimization Engine.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.cost_correlation import CostAttributionLevel


class DataSourceStatus(str, Enum):
    """Availability of an upstream data source for one resource."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNSUPPORTED = "unsupported"


class IntelligenceMetricPoint(BaseModel):
    """One normalized CloudWatch datapoint."""

    metric_name: str
    timestamp: datetime
    value: Optional[Decimal] = Field(
        default=None,
        description="Null when CloudWatch returned no value for the point.",
    )
    unit: str
    statistic: str


class ResourceMetricsIntelligence(BaseModel):
    """CloudWatch metrics block for one resource."""

    status: DataSourceStatus
    records: List[IntelligenceMetricPoint] = Field(default_factory=list)
    metrics_with_data: List[str] = Field(default_factory=list)
    metrics_without_data: List[str] = Field(default_factory=list)
    error: Optional[str] = Field(
        default=None,
        description="Present when status is unavailable.",
    )


class ResourceCostIntelligence(BaseModel):
    """Cost correlation block for one resource."""

    status: DataSourceStatus
    cost: Optional[Decimal] = Field(
        default=None,
        description="Allocated cost for the window. Null when unavailable or absent.",
    )
    currency: Optional[str] = None
    attribution: CostAttributionLevel = CostAttributionLevel.NONE
    pool_service: Optional[str] = None
    pool_region: Optional[str] = None
    pool_total: Optional[Decimal] = None
    resources_in_pool: Optional[int] = None
    error: Optional[str] = Field(
        default=None,
        description="Present when the cost correlation source failed globally.",
    )


class ResourceIntelligenceRecord(BaseModel):
    """Unified intelligence record for one supported cloud resource."""

    account_id: int
    aws_account_id: str
    resource_id: str
    resource_type: str
    service: str
    region: str
    status: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    cost: Optional[Decimal] = Field(
        default=None,
        description="Top-level allocated cost (null when missing).",
    )
    currency: Optional[str] = None
    cost_attribution: CostAttributionLevel = CostAttributionLevel.NONE
    cost_detail: ResourceCostIntelligence
    metrics: ResourceMetricsIntelligence


class ResourceIntelligenceResponse(BaseModel):
    """Intelligence report for one account and time windows."""

    account_id: int
    aws_account_id: str
    cost_start_date: date
    cost_end_date: date
    metrics_start_time: datetime
    metrics_end_time: datetime
    resources: List[ResourceIntelligenceRecord] = Field(default_factory=list)
    total: int = Field(description="Number of intelligence records returned.")
