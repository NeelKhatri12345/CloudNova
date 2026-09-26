"""
Optimization finding schemas — deterministic rule engine output.

Findings are suitable for future persistence via the existing
``Recommendation`` ORM (``recommendation_type`` maps to ``rule_id``).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class FindingSeverity(str, Enum):
    """Impact level for an actionable optimization finding."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class FindingConfidence(str, Enum):
    """Certainty level for a finding's conclusion."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INSUFFICIENT_DATA = "insufficient_data"


class OptimizationFinding(BaseModel):
    """One deterministic optimization finding for a cloud resource."""

    account_id: int
    aws_account_id: str
    resource_id: str
    resource_type: str
    service: str
    region: str
    rule_id: str = Field(description="Stable rule identifier (e.g. ec2_idle_underutilized).")
    title: str
    severity: FindingSeverity
    reason: str
    evidence: Dict[str, Any] = Field(default_factory=dict)
    estimated_monthly_savings: Optional[Decimal] = Field(
        default=None,
        description="Nullable monthly savings estimate. Never zero-filled when unknown.",
    )
    currency: Optional[str] = None
    confidence: FindingConfidence
    recommended_action: str
    # Execution metadata (populated from IAM registry when findings are returned)
    remediation_supported: bool = Field(
        default=False,
        description="True if CloudNova has an implemented executor for this rule.",
    )
    remediation_action: Optional[str] = Field(
        default=None,
        description="Human-readable description of the AWS action that will be performed.",
    )
    required_permissions: List[str] = Field(
        default_factory=list,
        description="IAM permissions required to execute this recommendation.",
    )


class OptimizationFindingsResponse(BaseModel):
    """Optimization analysis report for one account."""

    account_id: int
    aws_account_id: str
    cost_start_date: date
    cost_end_date: date
    metrics_start_time: datetime
    metrics_end_time: datetime
    findings: List[OptimizationFinding] = Field(default_factory=list)
    total: int = Field(description="Number of findings returned after filters.")
