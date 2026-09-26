"""
DynamoDB over-provisioned capacity rule.

Detects PROVISIONED tables where provisioned capacity significantly exceeds
consumed capacity. Uses inventory metadata (provisioned) and requires
CloudWatch consumed capacity evidence where available.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import DataSourceStatus, ResourceIntelligenceRecord
from app.services.optimization.rules.base import (
    average_metric,
    build_finding,
    metric_values,
    monthly_savings_from_record,
)

RULE_ID = "dynamodb_overprovisioned_capacity"

# If consumed capacity is less than this fraction of provisioned → overprovisioned
_UTILIZATION_THRESHOLD = Decimal("0.25")  # < 25% utilization


class DynamoDBOverprovisionedRule:
    rule_id = RULE_ID

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type == ResourceType.DYNAMODB_TABLE.value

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
        if status not in ("active", ""):
            return None

        billing_mode = record.metadata.get("billing_mode", "PROVISIONED")
        if billing_mode == "PAY_PER_REQUEST":
            return None  # On-demand tables don't have provisioned capacity

        read_capacity = record.metadata.get("read_capacity")
        write_capacity = record.metadata.get("write_capacity")

        if not read_capacity and not write_capacity:
            return None  # Cannot evaluate without provisioned capacity info

        metrics = record.metrics
        if metrics.status != DataSourceStatus.AVAILABLE:
            # Inventory-only finding: note that metrics unavailable
            return build_finding(
                record,
                rule_id=RULE_ID,
                title="DynamoDB provisioned capacity analysis incomplete",
                severity=FindingSeverity.INFO,
                reason="Cannot assess DynamoDB capacity utilization without CloudWatch metrics.",
                evidence={
                    "billing_mode": billing_mode,
                    "provisioned_read_capacity_units": read_capacity,
                    "provisioned_write_capacity_units": write_capacity,
                    "metrics_status": metrics.status.value,
                },
                confidence=FindingConfidence.INSUFFICIENT_DATA,
                recommended_action=(
                    "Enable CloudWatch metrics for this DynamoDB table to assess "
                    "actual vs provisioned capacity utilization."
                ),
            )

        consumed_read_values = metric_values(metrics.records, "ConsumedReadCapacityUnits")
        consumed_write_values = metric_values(metrics.records, "ConsumedWriteCapacityUnits")

        if not consumed_read_values and not consumed_write_values:
            return None  # Metrics available but no data for DynamoDB capacity

        avg_consumed_read = average_metric(metrics.records, "ConsumedReadCapacityUnits") or Decimal(
            "0"
        )
        avg_consumed_write = average_metric(
            metrics.records, "ConsumedWriteCapacityUnits"
        ) or Decimal("0")

        # Calculate utilization rates
        read_util = (
            avg_consumed_read / Decimal(str(read_capacity))
            if read_capacity and read_capacity > 0
            else None
        )
        write_util = (
            avg_consumed_write / Decimal(str(write_capacity))
            if write_capacity and write_capacity > 0
            else None
        )

        # Only flag if BOTH read and write are under-utilized (or one is zero)
        read_low = read_util is None or read_util < _UTILIZATION_THRESHOLD
        write_low = write_util is None or write_util < _UTILIZATION_THRESHOLD

        if not (read_low and write_low):
            return None

        monthly_savings, currency = monthly_savings_from_record(
            record, cost_start_date, cost_end_date
        )

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="DynamoDB table with over-provisioned capacity",
            severity=FindingSeverity.MEDIUM,
            reason=(
                f"Table is PROVISIONED but read utilization is "
                f"{(read_util * 100).quantize(Decimal('0.1')) if read_util else 'N/A'}% "
                f"and write utilization is "
                f"{(write_util * 100).quantize(Decimal('0.1')) if write_util else 'N/A'}% "
                f"(threshold: {_UTILIZATION_THRESHOLD * 100}%)."
            ),
            evidence={
                "billing_mode": billing_mode,
                "provisioned_read_capacity_units": read_capacity,
                "provisioned_write_capacity_units": write_capacity,
                "average_consumed_read_units": str(avg_consumed_read.quantize(Decimal("0.01"))),
                "average_consumed_write_units": str(avg_consumed_write.quantize(Decimal("0.01"))),
                "read_utilization_pct": (
                    str((read_util * 100).quantize(Decimal("0.1"))) if read_util else None
                ),
                "write_utilization_pct": (
                    str((write_util * 100).quantize(Decimal("0.1"))) if write_util else None
                ),
                "utilization_threshold_pct": str(_UTILIZATION_THRESHOLD * 100),
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                "Consider switching to PAY_PER_REQUEST (on-demand) mode for variable workloads, "
                "or reduce provisioned capacity to match actual consumption. "
                "Validate peak traffic patterns before changing capacity mode."
            ),
            estimated_monthly_savings=monthly_savings,
            currency=currency,
        )
