"""
Savings measurement API schemas.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.models.enums import SavingsMeasurementBasis, SavingsMeasurementStatus
from app.schemas.base import BaseResponseSchema


class SavingsMeasurementResponse(BaseResponseSchema):
    approval_request_id: int
    aws_account_id: int
    rule_id: str
    resource_id: str
    resource_type: str
    service: str
    region: str
    execution_at: Optional[datetime] = None
    estimated_savings: Optional[Decimal] = Field(
        default=None,
        description="Immutable pre-execution monthly estimate from the approval.",
    )
    currency: str
    baseline_start_date: Optional[date] = None
    baseline_end_date: Optional[date] = None
    observation_start_date: Optional[date] = None
    observation_end_date: Optional[date] = None
    baseline_cost: Optional[Decimal] = Field(
        default=None,
        description="Observed cost in the baseline window. Null when not yet measurable.",
    )
    observation_cost: Optional[Decimal] = Field(
        default=None,
        description="Observed cost in the observation window. Null when not yet measurable.",
    )
    realized_savings: Optional[Decimal] = Field(
        default=None,
        description="baseline_cost - observation_cost for the measured windows. May be negative.",
    )
    realized_savings_monthly: Optional[Decimal] = Field(
        default=None,
        description="Monthly extrapolation of realized_savings over the observation window.",
    )
    measurement_basis: SavingsMeasurementBasis
    measurement_status: SavingsMeasurementStatus
    details: Dict[str, Any] = Field(default_factory=dict)
    measured_at: Optional[datetime] = None


class SavingsMeasurementListResponse(BaseModel):
    measurements: List[SavingsMeasurementResponse] = Field(default_factory=list)
    total: int = 0


class SavingsSummaryResponse(BaseModel):
    account_id: int
    aws_account_id: str
    total_estimated_monthly_savings: Decimal = Field(
        description="Sum of estimated_savings on measured/eligible executed approvals.",
    )
    total_realized_monthly_savings: Optional[Decimal] = Field(
        default=None,
        description="Sum of realized_savings_monthly where status=measured. Null if none measured.",
    )
    measured_count: int = 0
    awaiting_data_count: int = 0
    insufficient_data_count: int = 0
    currency: str = "USD"
