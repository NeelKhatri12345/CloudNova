"""
CloudWatch Logs retention rules.

A. Log groups with no retention policy (Never Expire) — logs accumulate forever.
B. Log groups with very long retention periods where shorter may be sufficient.

CloudWatch Logs retention is safe to set via logs:PutRetentionPolicy
after human approval.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID_INFINITE = "cloudwatch_log_retention_not_set"
RULE_ID_EXCESSIVE = "cloudwatch_log_retention_excessive"

# Log groups with no retention policy → always flag
# Log groups with retention > this threshold → flag as excessive
_EXCESSIVE_RETENTION_DAYS = 365

# Recommended default retention if none is set (informational only)
_RECOMMENDED_RETENTION_DAYS = 90

# CloudWatch Logs storage cost per GB/month (approximate)
_CW_LOGS_COST_PER_GB = Decimal("0.03")

# Minimum stored bytes to flag (avoid flagging empty log groups)
_MIN_STORED_BYTES_THRESHOLD = 1 * 1024 * 1024  # 1 MB


class CloudWatchLogRetentionNotSetRule:
    rule_id = RULE_ID_INFINITE

    def evaluate_inventory(
        self,
        *,
        account_id: int,
        aws_account_id: str,
        resource_id: str,
        region: str,
        status: Optional[str],
        metadata: Dict[str, Any],
    ) -> Optional[OptimizationFinding]:
        retention_days = metadata.get("retention_in_days")
        if retention_days is not None:
            return None  # Has a retention policy

        stored_bytes = metadata.get("stored_bytes", 0) or 0
        if stored_bytes < _MIN_STORED_BYTES_THRESHOLD:
            return None  # Empty or tiny log group — not worth flagging

        stored_gb = metadata.get("stored_gb", stored_bytes / (1024 ** 3))
        estimated_cost = float(stored_gb) * float(_CW_LOGS_COST_PER_GB)

        severity = FindingSeverity.MEDIUM
        if stored_gb > 100:
            severity = FindingSeverity.HIGH

        estimated_savings = Decimal(str(round(estimated_cost, 2))) if stored_gb > 0.01 else None

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.CLOUDWATCH_LOG_GROUP.value,
            service="cloudwatch",
            region=region,
            rule_id=RULE_ID_INFINITE,
            title="CloudWatch log group with no retention policy",
            severity=severity,
            reason=(
                f"Log group '{resource_id}' has no retention period configured (Never Expire). "
                f"It stores {round(stored_gb, 2)} GB of log data. "
                "Logs accumulate indefinitely, increasing storage costs."
            ),
            evidence={
                "retention_in_days": None,
                "stored_bytes": stored_bytes,
                "stored_gb": round(stored_gb, 4),
                "estimated_monthly_cost_usd": round(estimated_cost, 4),
                "recommended_retention_days": _RECOMMENDED_RETENTION_DAYS,
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                f"Set a retention policy on this log group. "
                f"A {_RECOMMENDED_RETENTION_DAYS}-day retention is a common default. "
                "Adjust based on compliance and operational requirements. "
                "CloudNova can apply a retention policy after approval."
            ),
            estimated_monthly_savings=estimated_savings,
            currency="USD",
        )


class CloudWatchLogRetentionExcessiveRule:
    rule_id = RULE_ID_EXCESSIVE

    def evaluate_inventory(
        self,
        *,
        account_id: int,
        aws_account_id: str,
        resource_id: str,
        region: str,
        status: Optional[str],
        metadata: Dict[str, Any],
    ) -> Optional[OptimizationFinding]:
        retention_days = metadata.get("retention_in_days")
        if retention_days is None:
            return None  # No retention set — handled by the other rule

        if retention_days <= _EXCESSIVE_RETENTION_DAYS:
            return None  # Not excessive

        stored_bytes = metadata.get("stored_bytes", 0) or 0
        if stored_bytes < _MIN_STORED_BYTES_THRESHOLD:
            return None

        stored_gb = metadata.get("stored_gb", stored_bytes / (1024 ** 3))
        # Very rough savings estimate: stored data would decrease with shorter retention
        # Cannot be precise without knowing ingestion rate; use null
        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.CLOUDWATCH_LOG_GROUP.value,
            service="cloudwatch",
            region=region,
            rule_id=RULE_ID_EXCESSIVE,
            title="CloudWatch log group with long retention period",
            severity=FindingSeverity.LOW,
            reason=(
                f"Log group '{resource_id}' has a {retention_days}-day retention policy "
                f"(threshold: {_EXCESSIVE_RETENTION_DAYS} days). "
                f"Storing {round(stored_gb, 2)} GB for {retention_days} days may exceed compliance needs."
            ),
            evidence={
                "retention_in_days": retention_days,
                "retention_threshold_days": _EXCESSIVE_RETENTION_DAYS,
                "stored_bytes": stored_bytes,
                "stored_gb": round(stored_gb, 4),
                "recommended_retention_days": _RECOMMENDED_RETENTION_DAYS,
            },
            confidence=FindingConfidence.MEDIUM,
            recommended_action=(
                f"Review whether {retention_days} days of log retention is required for "
                "compliance or operational needs. "
                f"If {_RECOMMENDED_RETENTION_DAYS} days or less is sufficient, "
                "reduce the retention policy to lower storage costs."
            ),
        )
