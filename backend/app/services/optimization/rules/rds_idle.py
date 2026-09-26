"""
RDS idle / underutilized instance rule.

Evidence: low CPU + near-zero connections over observation window.
Both conditions must be met to avoid false positives.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import DataSourceStatus, ResourceIntelligenceRecord
from app.services.optimization.rules.base import (
    MIN_CPU_DATAPOINTS,
    average_metric,
    build_finding,
    metric_values,
    monthly_savings_from_record,
)

RULE_ID = "rds_idle"

# RDS average CPU below this threshold (with near-zero connections) → idle
RDS_IDLE_CPU_THRESHOLD = Decimal("5")
# Average database connections at or below this → idle signal
RDS_IDLE_CONNECTIONS_THRESHOLD = Decimal("1")


class RdsIdleRule:
    rule_id = RULE_ID

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type in (
            ResourceType.RDS_INSTANCE.value,
            ResourceType.RDS_CLUSTER.value,
        )

    def evaluate(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> Optional[object]:
        if not self.applies_to(record):
            return None

        status = (record.status or "").lower()
        if status not in ("available", ""):
            return None

        metrics = record.metrics
        if metrics.status != DataSourceStatus.AVAILABLE:
            return build_finding(
                record,
                rule_id=RULE_ID,
                title="RDS idle analysis incomplete",
                severity=FindingSeverity.INFO,
                reason="Cannot assess RDS utilization without CloudWatch metrics.",
                evidence={"metrics_status": metrics.status.value},
                confidence=FindingConfidence.INSUFFICIENT_DATA,
                recommended_action=(
                    "Ensure CloudWatch metrics are available for this RDS instance."
                ),
            )

        cpu_values = metric_values(metrics.records, "CPUUtilization")
        if len(cpu_values) < MIN_CPU_DATAPOINTS:
            return None  # Not enough data — do not raise a false finding

        avg_cpu = average_metric(metrics.records, "CPUUtilization")
        if avg_cpu is None or avg_cpu >= RDS_IDLE_CPU_THRESHOLD:
            return None

        avg_connections = average_metric(metrics.records, "DatabaseConnections")
        connections_confirmed = (
            avg_connections is not None and avg_connections <= RDS_IDLE_CONNECTIONS_THRESHOLD
        )
        if not connections_confirmed:
            # CPU is low but connections data is missing or non-zero — not confident enough
            return None

        monthly_savings, currency = monthly_savings_from_record(
            record, cost_start_date, cost_end_date
        )

        engine = record.metadata.get("engine", "")
        instance_class = record.metadata.get("instance_class", "")

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="Idle RDS instance",
            severity=FindingSeverity.HIGH,
            reason=(
                f"RDS instance averaged {avg_cpu.quantize(Decimal('0.01'))}% CPU "
                f"and {avg_connections.quantize(Decimal('0.01'))} connections "
                f"over the analysis window. Both are below idle thresholds."
            ),
            evidence={
                "status": record.status,
                "average_cpu_percent": str(avg_cpu.quantize(Decimal("0.01"))),
                "cpu_threshold_percent": str(RDS_IDLE_CPU_THRESHOLD),
                "average_connections": str(avg_connections.quantize(Decimal("0.01"))),
                "connections_threshold": str(RDS_IDLE_CONNECTIONS_THRESHOLD),
                "cpu_datapoint_count": len(cpu_values),
                "engine": engine,
                "instance_class": instance_class,
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                "Review whether this RDS instance is actively used. "
                "Consider stopping it if it supports workloads that are temporarily idle. "
                "Do not delete without confirming data is no longer needed."
            ),
            estimated_monthly_savings=monthly_savings,
            currency=currency,
        )
