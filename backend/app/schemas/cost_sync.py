"""
Cost sync schemas — request and response types for POST /cost/sync.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.cost_explorer import CostMetric, Granularity


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------

class CostSyncRequest(BaseModel):
    """Body for POST /cost/sync."""

    account_id: int = Field(
        ge=1,
        description="Database ID of the AWS account to sync cost data for.",
    )
    days: int = Field(
        default=30,
        ge=1,
        le=365,
        description=(
            "How many trailing days of cost data to fetch from Cost Explorer. "
            "For MONTHLY granularity this is rounded to the nearest full calendar month."
        ),
    )
    granularity: Granularity = Field(
        default=Granularity.DAILY,
        description="Time granularity — DAILY or MONTHLY.",
    )
    metric: CostMetric = Field(
        default=CostMetric.UNBLENDED_COST,
        description="Cost metric to pull from Cost Explorer.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "account_id": 1,
                "days": 30,
                "granularity": "DAILY",
                "metric": "UnblendedCost",
            }
        }
    }


# ---------------------------------------------------------------------------
# Response
# ---------------------------------------------------------------------------

class CostSyncResponse(BaseModel):
    """Summary returned by POST /cost/sync."""

    aws_account_id: str = Field(
        description="12-digit AWS account ID that was synced.",
    )
    synced_at: datetime = Field(
        description="UTC timestamp when the sync completed.",
    )
    granularity: Granularity
    metric: CostMetric

    # Counts
    imported: int = Field(
        description="New CostRecord rows inserted.",
    )
    updated: int = Field(
        description="Existing CostRecord rows whose amount changed.",
    )
    skipped: int = Field(
        description="Records whose amount was identical — no write needed.",
    )
    total_fetched: int = Field(
        description="Total (service, period, region) data points fetched from CE.",
    )

    errors: list[str] = Field(
        default_factory=list,
        description="Any non-fatal warnings or per-record errors encountered.",
    )
