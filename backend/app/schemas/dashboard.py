"""
Dashboard schemas — response shape for GET /dashboard.
"""
from __future__ import annotations

from datetime import date, datetime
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


# ---------------------------------------------------------------------------
# Connected account summary (no cost data, just identity)
# ---------------------------------------------------------------------------


class ConnectedAccount(BaseModel):
    """Brief summary of one connected AWS account."""

    id: int = Field(description="Database ID of the account.")
    aws_account_id: str = Field(description="12-digit AWS account ID.")
    account_name: Optional[str] = Field(
        default=None, description="Account alias / friendly name."
    )
    default_region: str
    is_active: bool

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Dashboard response
# ---------------------------------------------------------------------------


class DashboardResponse(BaseModel):
    """Full dashboard payload returned by GET /dashboard.

    Cost metrics are aggregated across **all** active accounts owned by
    the authenticated user.  Accounts with no synced data still appear in
    ``connected_accounts`` but contribute zero to the cost figures.
    """

    generated_at: datetime = Field(
        description="UTC timestamp when this response was assembled."
    )

    # ── Date window used for cost computations ───────────────────────────
    window_start: date = Field(description="Inclusive start of the analytics window.")
    window_end: date = Field(description="Inclusive end of the analytics window.")
    currency: str = "USD"

    # ── Accounts ─────────────────────────────────────────────────────────
    connected_accounts: List[ConnectedAccount] = Field(
        default_factory=list,
        description="All active AWS accounts connected by the user.",
    )
    account_count: int = Field(description="Number of connected active accounts.")

    # ── Spend totals ─────────────────────────────────────────────────────
    total_spend: Decimal = Field(
        description="Total spend across all accounts in the window."
    )
    monthly_spend: List[MonthlySpendPoint] = Field(
        default_factory=list,
        description="Per-calendar-month totals (all accounts combined).",
    )
    daily_spend: List[SpendDataPoint] = Field(
        default_factory=list,
        description="Per-day totals (DAILY granularity rows, all accounts combined).",
    )

    # ── Rankings (top 5 across all accounts) ─────────────────────────────
    top_services: List[RankedEntry] = Field(
        default_factory=list,
        description="Top 5 AWS services by spend across all accounts.",
    )
    top_regions: List[RankedEntry] = Field(
        default_factory=list,
        description="Top 5 AWS regions by spend across all accounts.",
    )

    # ── Trend ─────────────────────────────────────────────────────────────
    spend_trend: List[TrendDataPoint] = Field(
        default_factory=list,
        description=(
            "Daily spend time-series with 7-day rolling average "
            "(all accounts combined)."
        ),
    )

    # ── MoM ──────────────────────────────────────────────────────────────
    month_over_month: Optional[MonthOverMonth] = Field(
        default=None,
        description=(
            "Month-over-month comparison for the last two calendar months. "
            "None when fewer than two months of data exist."
        ),
    )
