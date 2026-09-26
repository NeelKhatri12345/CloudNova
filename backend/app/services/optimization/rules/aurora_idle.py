"""
Aurora cluster idle rule.

Evidence: low CPU + near-zero connections on the cluster (not per instance).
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

RULE_ID = "aurora_idle"

AURORA_IDLE_CPU_THRESHOLD = Decimal("5")
AURORA_IDLE_CONNECTIONS_THRESHOLD = Decimal("1")


class AuroraIdleRule:
    rule_id = RULE_ID

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type == ResourceType.RDS_CLUSTER.value

    def evaluate(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> Optional[object]:
        if not self.applies_to(record):
            return None

        # Engine must be Aurora
        engine = (record.metadata.get("engine") or "").lower()
        if "aurora" not in engine:
            return None

        status = (record.status or "").lower()
        if status not in ("available", ""):
            return None

        metrics = record.metrics
        if metrics.status != DataSourceStatus.AVAILABLE:
            return None  # Skip quietly — Aurora metrics may legitimately be unavailable

        cpu_values = metric_values(metrics.records, "CPUUtilization")
        if len(cpu_values) < MIN_CPU_DATAPOINTS:
            return None

        avg_cpu = average_metric(metrics.records, "CPUUtilization")
        if avg_cpu is None or avg_cpu >= AURORA_IDLE_CPU_THRESHOLD:
            return None

        avg_connections = average_metric(metrics.records, "DatabaseConnections")
        if avg_connections is None or avg_connections > AURORA_IDLE_CONNECTIONS_THRESHOLD:
            return None

        monthly_savings, currency = monthly_savings_from_record(
            record, cost_start_date, cost_end_date
        )

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="Idle Aurora cluster",
            severity=FindingSeverity.HIGH,
            reason=(
                f"Aurora cluster averaged {avg_cpu.quantize(Decimal('0.01'))}% CPU "
                f"and {avg_connections.quantize(Decimal('0.01'))} connections. "
                "Both are below idle thresholds."
            ),
            evidence={
                "status": record.status,
                "engine": engine,
                "average_cpu_percent": str(avg_cpu.quantize(Decimal("0.01"))),
                "cpu_threshold_percent": str(AURORA_IDLE_CPU_THRESHOLD),
                "average_connections": str(avg_connections.quantize(Decimal("0.01"))),
                "connections_threshold": str(AURORA_IDLE_CONNECTIONS_THRESHOLD),
                "cpu_datapoint_count": len(cpu_values),
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                "Review whether this Aurora cluster serves any active workloads. "
                "Consider stopping writer/reader instances if workloads are temporarily idle. "
                "Aurora Serverless may be more cost-effective for intermittent workloads."
            ),
            estimated_monthly_savings=monthly_savings,
            currency=currency,
        )
