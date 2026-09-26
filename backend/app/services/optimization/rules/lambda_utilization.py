"""
Lambda utilization rules.

A. Low-invocation Lambda (rarely called functions).
B. Lambda memory right-sizing opportunity (high memory, short duration).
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
    sum_metric,
)

RULE_ID_LOW = "lambda_low_invocation_rate"
RULE_ID_MEMORY = "lambda_memory_rightsizing"

# Functions with fewer than this many invocations total over the window → low utilization
_LOW_INVOCATION_THRESHOLD = Decimal("100")

# Memory threshold for potential rightsizing: >= this MB and avg duration is short
_HIGH_MEMORY_MB_THRESHOLD = 512
_SHORT_DURATION_MS_THRESHOLD = Decimal("200")  # avg < 200 ms


class LambdaLowInvocationRule:
    rule_id = RULE_ID_LOW

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type == ResourceType.LAMBDA_FUNCTION.value

    def evaluate(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> Optional[object]:
        if not self.applies_to(record):
            return None

        metrics = record.metrics
        if metrics.status != DataSourceStatus.AVAILABLE:
            return None  # Skip gracefully

        invocation_values = metric_values(metrics.records, "Invocations")
        if not invocation_values:
            # No invocation data — cannot conclude
            return None

        total_invocations = sum_metric(metrics.records, "Invocations")
        if total_invocations is None or total_invocations >= _LOW_INVOCATION_THRESHOLD:
            return None

        error_count = sum_metric(metrics.records, "Errors") or Decimal("0")
        throttle_count = sum_metric(metrics.records, "Throttles") or Decimal("0")
        memory_mb = record.metadata.get("memory_mb", 128)
        runtime = record.metadata.get("runtime", "unknown")

        return build_finding(
            record,
            rule_id=RULE_ID_LOW,
            title="Lambda function with very low invocation rate",
            severity=FindingSeverity.LOW,
            reason=(
                f"Function had only {total_invocations} invocations over the analysis window "
                f"(threshold: {_LOW_INVOCATION_THRESHOLD})."
            ),
            evidence={
                "total_invocations": str(total_invocations),
                "invocation_threshold": str(_LOW_INVOCATION_THRESHOLD),
                "total_errors": str(error_count),
                "total_throttles": str(throttle_count),
                "memory_mb": memory_mb,
                "runtime": runtime,
                "status": record.status,
            },
            confidence=FindingConfidence.MEDIUM,
            recommended_action=(
                "Verify whether this function is still needed. "
                "Unused functions with allocated memory above 128 MB incur standby costs. "
                "Consider reducing memory or removing if no longer in use."
            ),
        )


class LambdaMemoryRightsizingRule:
    rule_id = RULE_ID_MEMORY

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type == ResourceType.LAMBDA_FUNCTION.value

    def evaluate(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> Optional[object]:
        if not self.applies_to(record):
            return None

        memory_mb = record.metadata.get("memory_mb")
        if memory_mb is None or memory_mb < _HIGH_MEMORY_MB_THRESHOLD:
            return None  # Only flag high-memory functions

        metrics = record.metrics
        if metrics.status != DataSourceStatus.AVAILABLE:
            return None

        invocations = sum_metric(metrics.records, "Invocations")
        if not invocations or invocations < Decimal("10"):
            return None  # Not enough invocations to analyze duration meaningfully

        avg_duration = average_metric(metrics.records, "Duration")
        if avg_duration is None or avg_duration >= _SHORT_DURATION_MS_THRESHOLD:
            return None  # Duration is not notably short

        return build_finding(
            record,
            rule_id=RULE_ID_MEMORY,
            title="Lambda memory right-sizing opportunity",
            severity=FindingSeverity.LOW,
            reason=(
                f"Function has {memory_mb} MB allocated but averages only "
                f"{avg_duration.quantize(Decimal('0.1'))} ms execution duration. "
                "High memory with very short duration may indicate over-provisioning."
            ),
            evidence={
                "configured_memory_mb": memory_mb,
                "memory_threshold_mb": _HIGH_MEMORY_MB_THRESHOLD,
                "average_duration_ms": str(avg_duration.quantize(Decimal("0.1"))),
                "duration_threshold_ms": str(_SHORT_DURATION_MS_THRESHOLD),
                "total_invocations": str(invocations),
                "runtime": record.metadata.get("runtime", "unknown"),
            },
            confidence=FindingConfidence.MEDIUM,
            recommended_action=(
                "Use AWS Lambda Power Tuning or review execution profiles to determine "
                "if a lower memory setting delivers the same performance at lower cost. "
                "Test thoroughly before changing production functions."
            ),
        )
