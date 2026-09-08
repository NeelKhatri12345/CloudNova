"""
Cost API response schemas — focused views returned by the five /costs endpoints.

Each schema is a strict subset of ``CostAnalyticsResponse`` so the API layer
can project only the data each endpoint actually needs.  All fields that
originate from the analytics service are re-declared here (no inheritance from
the service schema) so OpenAPI generates self-contained, readable models.

The :class:`CostSyncResponse` schema lives in :mod:`app.schemas.cost_sync`
and is re-exported here for a single import surface.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.cost_analytics import (
    MonthlySpendPoint,
    MonthOverMonth,
    RankedEntry,
    SpendDataPoint,
    TrendDataPoint,
)
from app.schemas.cost_explorer import DailyServiceCostRecord
from app.schemas.cost_sync import CostSyncResponse as CostSyncResponse  # re-export


# ---------------------------------------------------------------------------
# GET /cost/analysis/daily — live Cost Explorer
# ---------------------------------------------------------------------------


class DailyCostAnalysisResponse(BaseModel):
    """Daily service cost rows fetched live from AWS Cost Explorer."""

    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    start_date: date = Field(description="Inclusive start date of the window.")
    end_date: date = Field(description="Inclusive end date of the window.")
    currency: str = Field(default="USD", description="ISO-4217 currency code.")
    total_cost: Decimal = Field(
        description="Sum of all charges in the requested window."
    )
    records: List[DailyServiceCostRecord] = Field(
        default_factory=list,
        description="Normalized daily rows: date, service, amount, currency.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "aws_account_id": "123456789012",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "currency": "USD",
                "total_cost": "1234.56",
                "records": [
                    {
                        "date": "2026-07-01",
                        "service": "Amazon EC2",
                        "amount": "40.00",
                        "currency": "USD",
                        "estimated": False,
                    }
                ],
            }
        }
    }


# ---------------------------------------------------------------------------
# GET /cost/analysis/services — live Cost Explorer
# ---------------------------------------------------------------------------


class ServiceCostAnalysisResponse(BaseModel):
    """Service-level cost totals aggregated live from AWS Cost Explorer."""

    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    start_date: date = Field(description="Inclusive start date of the window.")
    end_date: date = Field(description="Inclusive end date of the window.")
    currency: str = Field(default="USD", description="ISO-4217 currency code.")
    total_cost: Decimal = Field(
        description="Sum of all charges in the requested window."
    )
    services: List[RankedEntry] = Field(
        default_factory=list,
        description="AWS services ordered by spend descending.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "aws_account_id": "123456789012",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "currency": "USD",
                "total_cost": "1234.56",
                "services": [
                    {
                        "name": "Amazon EC2",
                        "amount": "800.00",
                        "currency": "USD",
                        "percentage": "64.84",
                    }
                ],
            }
        }
    }


# ---------------------------------------------------------------------------
# GET /costs/summary
# ---------------------------------------------------------------------------


class CostSummaryResponse(BaseModel):
    """Total spend + daily and monthly time-series for a date window."""

    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    start_date: date = Field(description="Inclusive start date of the window.")
    end_date: date = Field(description="Inclusive end date of the window.")
    currency: str = Field(default="USD", description="ISO-4217 currency code.")
    total_spend: Decimal = Field(
        description="Sum of all charges in the requested window."
    )
    daily_spend: List[SpendDataPoint] = Field(
        default_factory=list,
        description="Per-day totals (DAILY granularity records only).",
    )
    monthly_spend: List[MonthlySpendPoint] = Field(
        default_factory=list,
        description="Per-calendar-month totals.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "aws_account_id": "123456789012",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "currency": "USD",
                "total_spend": "1234.56",
                "daily_spend": [
                    {"date": "2026-07-01", "amount": "40.00", "currency": "USD"}
                ],
                "monthly_spend": [
                    {"year": 2026, "month": 7, "amount": "1234.56", "currency": "USD"}
                ],
            }
        }
    }


# ---------------------------------------------------------------------------
# GET /costs/trend
# ---------------------------------------------------------------------------


class CostTrendResponse(BaseModel):
    """Daily spend series with 7-day rolling average and month-over-month delta."""

    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    start_date: date
    end_date: date
    currency: str = Field(default="USD")
    spend_trend: List[TrendDataPoint] = Field(
        default_factory=list,
        description=(
            "Daily spend enriched with a 7-day trailing rolling average. "
            "``rolling_avg_7d`` is null for the first six points."
        ),
    )
    month_over_month: Optional[MonthOverMonth] = Field(
        default=None,
        description=(
            "Comparison of the last two calendar months present in the window. "
            "Null when fewer than two months of data exist."
        ),
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "aws_account_id": "123456789012",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "currency": "USD",
                "spend_trend": [
                    {
                        "date": "2026-07-01",
                        "amount": "40.00",
                        "currency": "USD",
                        "rolling_avg_7d": None,
                    }
                ],
                "month_over_month": None,
            }
        }
    }


# ---------------------------------------------------------------------------
# GET /costs/services
# ---------------------------------------------------------------------------


class CostServicesResponse(BaseModel):
    """Top-N AWS services by spend with percentage share of the window total."""

    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    start_date: date
    end_date: date
    currency: str = Field(default="USD")
    total_spend: Decimal = Field(
        description="Window total used to compute percentage shares."
    )
    top_services: List[RankedEntry] = Field(
        default_factory=list,
        description="Services ordered by spend descending.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "aws_account_id": "123456789012",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "currency": "USD",
                "total_spend": "1234.56",
                "top_services": [
                    {
                        "name": "Amazon EC2",
                        "amount": "800.00",
                        "currency": "USD",
                        "percentage": "64.84",
                    }
                ],
            }
        }
    }


# ---------------------------------------------------------------------------
# GET /costs/regions
# ---------------------------------------------------------------------------


class CostRegionsResponse(BaseModel):
    """Top-N AWS regions by spend with percentage share of the window total."""

    aws_account_id: str = Field(description="12-digit AWS account identifier.")
    start_date: date
    end_date: date
    currency: str = Field(default="USD")
    total_spend: Decimal = Field(
        description="Window total used to compute percentage shares."
    )
    top_regions: List[RankedEntry] = Field(
        default_factory=list,
        description="Regions ordered by spend descending.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "aws_account_id": "123456789012",
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "currency": "USD",
                "total_spend": "1234.56",
                "top_regions": [
                    {
                        "name": "us-east-1",
                        "amount": "1000.00",
                        "currency": "USD",
                        "percentage": "81.03",
                    }
                ],
            }
        }
    }
