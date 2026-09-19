"""
Shared helpers and base types for optimization rules.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from app.schemas.optimization import (
    FindingConfidence,
    FindingSeverity,
    OptimizationFinding,
)
from app.schemas.resource_intelligence import (
    DataSourceStatus,
    IntelligenceMetricPoint,
    ResourceIntelligenceRecord,
)

# Minimum non-null CPU datapoints required before idle analysis.
MIN_CPU_DATAPOINTS = 6

# Average CPU utilization below this threshold indicates underutilization.
EC2_IDLE_CPU_THRESHOLD = Decimal("10")

# gp3 storage is typically ~20% cheaper than gp2 (used only with observed cost).
GP2_TO_GP3_SAVINGS_RATIO = Decimal("0.20")

_MONTHLY_DAYS = Decimal("30")


def extrapolate_monthly_savings(
    cost: Decimal,
    cost_start_date: date,
    cost_end_date: date,
) -> Optional[Decimal]:
    """Convert a window cost into an approximate monthly savings figure."""
    days = (cost_end_date - cost_start_date).days
    if days <= 0:
        return None
    monthly = (cost / Decimal(days)) * _MONTHLY_DAYS
    return monthly.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def metric_values(
    records: List[IntelligenceMetricPoint],
    metric_name: str,
) -> List[Decimal]:
    """Return non-null values for a metric name."""
    return [
        point.value
        for point in records
        if point.metric_name == metric_name and point.value is not None
    ]


def average_metric(
    records: List[IntelligenceMetricPoint],
    metric_name: str,
) -> Optional[Decimal]:
    values = metric_values(records, metric_name)
    if not values:
        return None
    return sum(values) / Decimal(len(values))


def sum_metric(
    records: List[IntelligenceMetricPoint],
    metric_name: str,
) -> Optional[Decimal]:
    values = metric_values(records, metric_name)
    if not values:
        return None
    return sum(values)


def cost_available(record: ResourceIntelligenceRecord) -> bool:
    return (
        record.cost_detail.status == DataSourceStatus.AVAILABLE
        and record.cost is not None
    )


def monthly_savings_from_record(
    record: ResourceIntelligenceRecord,
    cost_start_date: date,
    cost_end_date: date,
) -> tuple[Optional[Decimal], Optional[str]]:
    """Return (monthly_savings, currency) when correlated cost is reliable."""
    if not cost_available(record):
        return None, None
    monthly = extrapolate_monthly_savings(
        record.cost,
        cost_start_date,
        cost_end_date,
    )
    return monthly, record.currency


def _get_iam_meta(rule_id: str):
    """Lazily import IAM registry to avoid circular imports."""
    try:
        from app.services.optimization.iam_permission_registry import get_rule_iam_metadata
        return get_rule_iam_metadata(rule_id)
    except Exception:
        return None


def build_finding(
    record: ResourceIntelligenceRecord,
    *,
    rule_id: str,
    title: str,
    severity: FindingSeverity,
    reason: str,
    evidence: Dict[str, Any],
    confidence: FindingConfidence,
    recommended_action: str,
    estimated_monthly_savings: Optional[Decimal] = None,
    currency: Optional[str] = None,
) -> OptimizationFinding:
    meta = _get_iam_meta(rule_id)
    return OptimizationFinding(
        account_id=record.account_id,
        aws_account_id=record.aws_account_id,
        resource_id=record.resource_id,
        resource_type=record.resource_type,
        service=record.service,
        region=record.region,
        rule_id=rule_id,
        title=title,
        severity=severity,
        reason=reason,
        evidence=evidence,
        estimated_monthly_savings=estimated_monthly_savings,
        currency=currency,
        confidence=confidence,
        recommended_action=recommended_action,
        remediation_supported=meta.remediation_supported if meta else False,
        remediation_action=meta.remediation_action if meta else None,
        required_permissions=list(meta.required_mutation_permissions) if meta else [],
    )


def build_inventory_finding(
    *,
    account_id: int,
    aws_account_id: str,
    resource_id: str,
    resource_type: str,
    service: str,
    region: str,
    rule_id: str,
    title: str,
    severity: FindingSeverity,
    reason: str,
    evidence: Dict[str, Any],
    confidence: FindingConfidence,
    recommended_action: str,
    estimated_monthly_savings: Optional[Decimal] = None,
    currency: Optional[str] = None,
) -> OptimizationFinding:
    meta = _get_iam_meta(rule_id)
    return OptimizationFinding(
        account_id=account_id,
        aws_account_id=aws_account_id,
        resource_id=resource_id,
        resource_type=resource_type,
        service=service,
        region=region,
        rule_id=rule_id,
        title=title,
        severity=severity,
        reason=reason,
        evidence=evidence,
        estimated_monthly_savings=estimated_monthly_savings,
        currency=currency,
        confidence=confidence,
        recommended_action=recommended_action,
        remediation_supported=meta.remediation_supported if meta else False,
        remediation_action=meta.remediation_action if meta else None,
        required_permissions=list(meta.required_mutation_permissions) if meta else [],
    )
