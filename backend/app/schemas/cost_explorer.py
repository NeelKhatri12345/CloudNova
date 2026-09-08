"""
Cost Explorer DTOs — all types returned by CostExplorerService.

No persistence. No ORM models. Pure Pydantic.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Granularity(str, Enum):
    """Time granularity for cost queries."""
    DAILY = "DAILY"
    MONTHLY = "MONTHLY"


class CostMetric(str, Enum):
    """Cost metric to retrieve from Cost Explorer."""
    UNBLENDED_COST = "UnblendedCost"
    BLENDED_COST = "BlendedCost"
    AMORTIZED_COST = "AmortizedCost"
    NET_AMORTIZED_COST = "NetAmortizedCost"
    NET_UNBLENDED_COST = "NetUnblendedCost"
    USAGE_QUANTITY = "UsageQuantity"
    NORMALIZED_USAGE_AMOUNT = "NormalizedUsageAmount"


# ---------------------------------------------------------------------------
# Request parameters
# ---------------------------------------------------------------------------

class DateRange(BaseModel):
    """Validated date range for a Cost Explorer query.

    The CE API requires start < end and both dates must be at most
    13 months ago (for DAILY) / 14 months ago (for MONTHLY).
    The end date is *exclusive* in the CE API (like Python's range).
    """

    start: date = Field(description="Inclusive start date (YYYY-MM-DD)")
    end: date = Field(description="Exclusive end date (YYYY-MM-DD)")

    @model_validator(mode="after")
    def _validate_range(self) -> "DateRange":
        if self.start >= self.end:
            raise ValueError(
                f"start ({self.start}) must be strictly before end ({self.end})"
            )
        return self

    @property
    def start_str(self) -> str:
        return self.start.strftime("%Y-%m-%d")

    @property
    def end_str(self) -> str:
        return self.end.strftime("%Y-%m-%d")


class CostQueryParams(BaseModel):
    """Parameters for a cost query.

    Provides sensible defaults so callers only need to supply what they care about.
    """

    date_range: DateRange
    granularity: Granularity = Granularity.DAILY
    metric: CostMetric = CostMetric.UNBLENDED_COST

    @classmethod
    def last_n_days(cls, n: int = 30, **kwargs) -> "CostQueryParams":
        """Convenience constructor for the last N days."""
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date()
        from datetime import timedelta
        return cls(
            date_range=DateRange(start=today - timedelta(days=n), end=today),
            granularity=Granularity.DAILY,
            **kwargs,
        )

    @classmethod
    def last_n_months(cls, n: int = 6, **kwargs) -> "CostQueryParams":
        """Convenience constructor for the last N calendar months."""
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date()
        # Start = first day of the month n months ago
        import calendar
        start_month = today.month - n
        start_year = today.year
        while start_month <= 0:
            start_month += 12
            start_year -= 1
        start = today.replace(year=start_year, month=start_month, day=1)
        # End = first day of current month (exclusive)
        end = today.replace(day=1)
        return cls(
            date_range=DateRange(start=start, end=end),
            granularity=Granularity.MONTHLY,
            **kwargs,
        )


# ---------------------------------------------------------------------------
# Shared primitives
# ---------------------------------------------------------------------------

class CostAmount(BaseModel):
    """A monetary or usage amount with its unit."""

    amount: Decimal = Field(description="Numeric amount")
    unit: str = Field(description="Currency (e.g. USD) or usage unit")

    @field_validator("amount", mode="before")
    @classmethod
    def _parse_amount(cls, v) -> Decimal:
        """Accept string amounts from the AWS API."""
        if isinstance(v, str):
            return Decimal(v)
        return Decimal(str(v))


class TimePeriod(BaseModel):
    """An inclusive start / exclusive end time window (mirrors CE API)."""

    start: date
    end: date

    @field_validator("start", "end", mode="before")
    @classmethod
    def _parse_date(cls, v) -> date:
        if isinstance(v, str):
            return date.fromisoformat(v)
        return v


# ---------------------------------------------------------------------------
# Daily cost DTOs
# ---------------------------------------------------------------------------

class DailyCostPoint(BaseModel):
    """Cost for a single day."""

    period: TimePeriod
    amount: CostAmount
    estimated: bool = Field(
        default=False,
        description="True when CE marks the period as an estimate",
    )


class DailyCostReport(BaseModel):
    """Daily cost breakdown for a date range."""

    aws_account_id: str
    metric: CostMetric
    date_range: DateRange
    data_points: List[DailyCostPoint] = Field(default_factory=list)
    total: CostAmount
    currency: str = "USD"


# ---------------------------------------------------------------------------
# Monthly cost DTOs
# ---------------------------------------------------------------------------

class MonthlyCostPoint(BaseModel):
    """Cost for a single calendar month."""

    period: TimePeriod
    amount: CostAmount
    estimated: bool = False


class MonthlyCostReport(BaseModel):
    """Monthly cost breakdown for a date range."""

    aws_account_id: str
    metric: CostMetric
    date_range: DateRange
    data_points: List[MonthlyCostPoint] = Field(default_factory=list)
    total: CostAmount
    currency: str = "USD"


# ---------------------------------------------------------------------------
# Service-wise cost DTOs
# ---------------------------------------------------------------------------

class ServiceCostEntry(BaseModel):
    """Cost attributed to one AWS service within a time period."""

    period: TimePeriod
    service_name: str
    amount: CostAmount
    estimated: bool = False


class ServiceCostReport(BaseModel):
    """Cost broken down by AWS service for a date range.

    ``by_service`` maps each service name to its aggregated total across
    all periods; ``detail`` lists every (period, service) pair for time-series use.
    """

    aws_account_id: str
    metric: CostMetric
    granularity: Granularity
    date_range: DateRange
    detail: List[ServiceCostEntry] = Field(default_factory=list)
    by_service: Dict[str, CostAmount] = Field(
        default_factory=dict,
        description="Aggregated total per service across all periods",
    )
    total: CostAmount
    currency: str = "USD"


# ---------------------------------------------------------------------------
# Region-wise cost DTOs
# ---------------------------------------------------------------------------

class RegionCostEntry(BaseModel):
    """Cost attributed to one AWS region within a time period."""

    period: TimePeriod
    region: str
    amount: CostAmount
    estimated: bool = False


class RegionCostReport(BaseModel):
    """Cost broken down by AWS region for a date range.

    ``by_region`` maps each region name to its aggregated total.
    """

    aws_account_id: str
    metric: CostMetric
    granularity: Granularity
    date_range: DateRange
    detail: List[RegionCostEntry] = Field(default_factory=list)
    by_region: Dict[str, CostAmount] = Field(
        default_factory=dict,
        description="Aggregated total per region across all periods",
    )
    total: CostAmount
    currency: str = "USD"


# ---------------------------------------------------------------------------
# Daily service cost DTOs (Step 1 — flat normalized records)
# ---------------------------------------------------------------------------

class DailyServiceCostRecord(BaseModel):
    """Flat daily cost row grouped by AWS service.

    Normalized shape for Cost Analysis Step 1:
    ``date``, ``service``, ``amount``, ``currency``.
    """

    model_config = ConfigDict(populate_by_name=True)

    usage_date: date = Field(
        description="Usage date (period start)",
        serialization_alias="date",
    )
    service: str = Field(description="AWS service name from Cost Explorer")
    amount: Decimal = Field(description="Unblended (or selected) cost amount")
    currency: str = Field(default="USD", description="ISO-4217 currency code")
    estimated: bool = Field(
        default=False,
        description="True when Cost Explorer marks the period as an estimate",
    )

    @field_validator("amount", mode="before")
    @classmethod
    def _parse_amount(cls, v) -> Decimal:
        if isinstance(v, str):
            return Decimal(v)
        return Decimal(str(v))


class DailyServiceCostReport(BaseModel):
    """Daily account costs grouped by AWS service for a date range."""

    aws_account_id: str
    metric: CostMetric
    date_range: DateRange
    records: List[DailyServiceCostRecord] = Field(default_factory=list)
    total: CostAmount
    currency: str = "USD"


# ---------------------------------------------------------------------------
# Collector DTO — SERVICE × REGION daily breakdown
# ---------------------------------------------------------------------------

class DailyServiceRegionCostRecord(BaseModel):
    """Normalised daily cost record grouped by AWS service *and* region.

    This is the DTO produced by ``CostExplorerCollector``.  One record
    represents the cost of a single (service, region) pair on a single day.
    """

    aws_account_id: str = Field(description="12-digit AWS account identifier")
    usage_date: date = Field(description="Period start date — the day this cost belongs to")
    service: str = Field(description="AWS service name as returned by Cost Explorer")
    region: str = Field(
        description="AWS region (empty string for globally-scoped services)"
    )
    amount: Decimal = Field(description="Cost amount")
    currency: str = Field(default="USD", description="ISO-4217 currency code")
    metric: str = Field(description="CE metric used, e.g. 'UnblendedCost'")
    estimated: bool = Field(
        default=False,
        description="True when Cost Explorer marks this period as an estimate",
    )

    @field_validator("amount", mode="before")
    @classmethod
    def _parse_amount(cls, v) -> Decimal:
        if isinstance(v, str):
            return Decimal(v)
        return Decimal(str(v))


class DailyServiceRegionCostReport(BaseModel):
    """Aggregated result from a ``CostExplorerCollector.collect()`` call.

    ``records`` is the flat list of per-(day, service, region) rows.
    ``total`` is the grand sum across all rows.
    """

    aws_account_id: str
    start_date: date
    end_date: date
    metric: str
    records: List[DailyServiceRegionCostRecord] = Field(default_factory=list)
    total: CostAmount
    currency: str = "USD"
