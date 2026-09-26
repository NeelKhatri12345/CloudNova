"""
EC2 idle / underutilized instance rule.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import DataSourceStatus, ResourceIntelligenceRecord
from app.services.optimization.rules.base import (
    EC2_IDLE_CPU_THRESHOLD,
    MIN_CPU_DATAPOINTS,
    average_metric,
    build_finding,
    metric_values,
    monthly_savings_from_record,
    sum_metric,
)

RULE_ID = "ec2_idle_underutilized"


class Ec2IdleRule:
    rule_id = RULE_ID

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type == ResourceType.EC2_INSTANCE.value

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
        if status != "running":
            return None

        metrics = record.metrics
        if metrics.status != DataSourceStatus.AVAILABLE:
            return build_finding(
                record,
                rule_id=RULE_ID,
                title="EC2 idle analysis incomplete",
                severity=FindingSeverity.INFO,
                reason="Cannot assess EC2 utilization without CloudWatch metrics.",
                evidence={
                    "metrics_status": metrics.status.value,
                    "metrics_error": metrics.error,
                },
                confidence=FindingConfidence.INSUFFICIENT_DATA,
                recommended_action=(
                    "Ensure CloudWatch metrics are available before considering "
                    "stop or rightsizing actions."
                ),
            )

        cpu_values = metric_values(metrics.records, "CPUUtilization")
        if len(cpu_values) < MIN_CPU_DATAPOINTS:
            return build_finding(
                record,
                rule_id=RULE_ID,
                title="EC2 idle analysis incomplete",
                severity=FindingSeverity.INFO,
                reason=(
                    f"Insufficient CPUUtilization datapoints "
                    f"({len(cpu_values)} < {MIN_CPU_DATAPOINTS})."
                ),
                evidence={
                    "cpu_datapoint_count": len(cpu_values),
                    "minimum_required": MIN_CPU_DATAPOINTS,
                    "metrics_with_data": metrics.metrics_with_data,
                },
                confidence=FindingConfidence.INSUFFICIENT_DATA,
                recommended_action=(
                    "Wait for more metric data or widen the metrics window before "
                    "evaluating idle instances."
                ),
            )

        avg_cpu = average_metric(metrics.records, "CPUUtilization")
        if avg_cpu is None or avg_cpu >= EC2_IDLE_CPU_THRESHOLD:
            return None

        network_in = sum_metric(metrics.records, "NetworkIn")
        network_out = sum_metric(metrics.records, "NetworkOut")
        low_network_confirmed = False
        if network_in is not None and network_out is not None:
            low_network_confirmed = network_in + network_out < Decimal("104857600")

        confidence = FindingConfidence.HIGH if low_network_confirmed else FindingConfidence.MEDIUM
        monthly_savings, currency = monthly_savings_from_record(
            record,
            cost_start_date,
            cost_end_date,
        )

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="Underutilized EC2 instance",
            severity=FindingSeverity.MEDIUM,
            reason=(
                f"Running instance averaged {avg_cpu.quantize(Decimal('0.01'))}% "
                f"CPU over the analysis window (threshold {EC2_IDLE_CPU_THRESHOLD}%)."
            ),
            evidence={
                "status": record.status,
                "average_cpu_percent": str(avg_cpu.quantize(Decimal("0.01"))),
                "cpu_datapoint_count": len(cpu_values),
                "cpu_threshold_percent": str(EC2_IDLE_CPU_THRESHOLD),
                "network_in_bytes_sum": str(network_in) if network_in is not None else None,
                "network_out_bytes_sum": str(network_out) if network_out is not None else None,
                "low_network_confirmed": low_network_confirmed,
                "instance_type": record.metadata.get("instance_type"),
            },
            confidence=confidence,
            recommended_action=(
                "Review for stop, schedule, or rightsizing. Do not stop solely on "
                "CPU without validating workload requirements."
            ),
            estimated_monthly_savings=monthly_savings,
            currency=currency,
        )
