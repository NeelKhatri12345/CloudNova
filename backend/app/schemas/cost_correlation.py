"""
Cost correlation API schemas.

These models describe how inventory resources relate to Cost Explorer
service/region cost pools.  They never represent true per-resource CE billing
unless AWS exposes that dimension (not available in the default sync path).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class CostAttributionLevel(str, Enum):
    """How cost was attributed to a resource."""

    SERVICE_REGION_ALLOCATED = "service_region_allocated"
    """Equal share of a matched service+region cost pool — not resource-level CE data."""

    NONE = "none"
    """No matching cost data (``cost`` is null)."""


class CorrelatedResourceCost(BaseModel):
    """One inventory resource with optional correlated cost for a date window."""

    account_id: int = Field(description="Database ID of the AWS account.")
    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    resource_id: str
    resource_type: str
    service: str
    region: str
    status: Optional[str] = None
    cost: Optional[Decimal] = Field(
        default=None,
        description="Allocated cost for the window. Null when no cost data exists.",
    )
    currency: Optional[str] = Field(
        default=None,
        description="ISO-4217 currency code when ``cost`` is present.",
    )
    attribution: CostAttributionLevel = Field(
        description="Whether cost is an allocated service/region share or absent.",
    )
    pool_service: Optional[str] = Field(
        default=None,
        description="Inventory service key of the matched cost pool.",
    )
    pool_region: Optional[str] = Field(
        default=None,
        description="Inventory region key of the matched cost pool.",
    )
    pool_total: Optional[Decimal] = Field(
        default=None,
        description="Total service+region cost before equal allocation.",
    )
    resources_in_pool: Optional[int] = Field(
        default=None,
        description="Number of billable resources sharing the pool.",
    )


class UnmatchedCostEntry(BaseModel):
    """Aggregated CE cost that could not be allocated to any inventory resource."""

    ce_service_name: str = Field(description="Raw Cost Explorer service name.")
    inventory_service: Optional[str] = Field(
        default=None,
        description="Mapped inventory service, if the CE name was recognized.",
    )
    region: str = Field(description="CE region dimension (may be empty for global services).")
    cost: Decimal
    currency: str
    reason: str = Field(
        description=(
            "Why the cost could not be allocated "
            "(e.g. no_matching_resources, unmapped_service)."
        ),
    )


class UnmatchedResourceEntry(BaseModel):
    """Inventory resource with no attributable cost for the requested window."""

    account_id: int
    aws_account_id: str
    resource_id: str
    resource_type: str
    service: str
    region: str
    status: Optional[str] = None
    reason: str = Field(
        description="Why no cost was attributed (e.g. no_cost_data, non_billable).",
    )


class CostCorrelationSummary(BaseModel):
    """Roll-up statistics for a correlation query."""

    total_cost: Decimal = Field(description="Sum of all CE cost in the window.")
    allocated_cost: Decimal = Field(description="Cost assigned to resources via equal split.")
    unattributed_cost: Decimal = Field(description="CE cost with no matching billable resources.")
    resource_count: int
    resources_with_cost: int
    resources_without_cost: int
    unmatched_cost_entries: int
    unmatched_resource_entries: int


class CostCorrelationResponse(BaseModel):
    """Correlated resource-cost view for one account and date window."""

    account_id: int
    aws_account_id: str
    start_date: date
    end_date: date
    currency: str
    resources: List[CorrelatedResourceCost] = Field(default_factory=list)
    unmatched_costs: List[UnmatchedCostEntry] = Field(default_factory=list)
    unmatched_resources: List[UnmatchedResourceEntry] = Field(default_factory=list)
    summary: CostCorrelationSummary
