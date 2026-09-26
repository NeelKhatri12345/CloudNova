"""
Cost analytics schemas — all DTOs returned by CostAnalyticsService.

These are read-only, purely derived from stored CostRecord data.
No AWS integration types leak into this module.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------


class CostAnalyticsRequest(BaseModel):
    """Query parameters for GET /cost/analytics."""

    account_id: int = Field(ge=1, description="Database ID of the AWS account.")
    start_date: date = Field(description="Inclusive start date (YYYY-MM-DD).")
    end_date: date = Field(description="Inclusive end date (YYYY-MM-DD).")
    top_n: int = Field(
        default=10,
        ge=1,
        le=50,
        description="How many entries to return in top-services / top-regions lists.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "account_id": 1,
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
                "top_n": 10,
            }
        }
    }


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


class SpendDataPoint(BaseModel):
    """A single (date, amount) pair in a time-series."""

    date: date
    amount: Decimal
    currency: str = "USD"


class MonthlySpendPoint(BaseModel):
    """Monthly aggregated spend."""

    year: int
    month: int
    amount: Decimal
    currency: str = "USD"

    @property
    def label(self) -> str:
        """Human-readable label, e.g. '2026-07'."""
        return f"{self.year:04d}-{self.month:02d}"


class RankedEntry(BaseModel):
    """A service or region with its aggregated spend and percentage share."""

    name: str = Field(description="Service name or region identifier.")
    amount: Decimal
    currency: str = "USD"
    percentage: Decimal = Field(
        description="Percentage of total spend over the requested window (0–100).",
    )


class TrendDataPoint(BaseModel):
    """Daily spend used for trend visualisation."""

    date: date
    amount: Decimal
    currency: str = "USD"
    # 7-day rolling average, None for the first six days in the window
    rolling_avg_7d: Optional[Decimal] = None


class MonthOverMonth(BaseModel):
    """Month-over-month spend comparison."""

    current_month_label: str = Field(description="e.g. '2026-07'")
    previous_month_label: str = Field(description="e.g. '2026-06'")
    current_amount: Decimal
    previous_amount: Decimal
    change_amount: Decimal = Field(description="current − previous (signed).")
    change_pct: Optional[Decimal] = Field(
        default=None,
        description="Percentage change (None when previous is zero).",
    )
    currency: str = "USD"


# ---------------------------------------------------------------------------
# Top-level response
# ---------------------------------------------------------------------------


class CostAnalyticsResponse(BaseModel):
    """Full cost analytics report for one AWS account and date window."""

    aws_account_id: str
    start_date: date
    end_date: date
    currency: str = "USD"

    # ── Totals ──────────────────────────────────────────────────────────
    total_spend: Decimal = Field(description="Sum of all charges in the window.")

    # ── Time-series ─────────────────────────────────────────────────────
    daily_spend: List[SpendDataPoint] = Field(
        default_factory=list,
        description="Per-day totals (DAILY granularity records only).",
    )
    monthly_spend: List[MonthlySpendPoint] = Field(
        default_factory=list,
        description="Per-calendar-month totals aggregated from all records.",
    )

    # ── Rankings ────────────────────────────────────────────────────────
    top_services: List[RankedEntry] = Field(
        default_factory=list,
        description="Top N AWS services by spend, descending.",
    )
    top_regions: List[RankedEntry] = Field(
        default_factory=list,
        description="Top N regions by spend, descending.",
    )

    # ── Trend ───────────────────────────────────────────────────────────
    spend_trend: List[TrendDataPoint] = Field(
        default_factory=list,
        description="Daily spend with 7-day rolling average for trend visualisation.",
    )

    # ── MoM ─────────────────────────────────────────────────────────────
    month_over_month: Optional[MonthOverMonth] = Field(
        default=None,
        description=(
            "Comparison of the last two calendar months present in the window. "
            "None when fewer than two months of data exist."
        ),
    )
