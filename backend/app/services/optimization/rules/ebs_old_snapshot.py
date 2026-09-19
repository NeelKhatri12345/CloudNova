"""
Old EBS snapshot rule.

Detects user-owned EBS snapshots older than a configurable threshold.
EBS snapshot storage is billed at ~$0.05/GB/month.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "ebs_old_snapshot"

# Flag snapshots older than this many days
_OLD_SNAPSHOT_THRESHOLD_DAYS = 180

# EBS snapshot storage cost per GB/month (approximate)
_SNAPSHOT_COST_PER_GB_MONTH = Decimal("0.05")


class EBSOldSnapshotRule:
    rule_id = RULE_ID

    def evaluate_inventory(
        self,
        *,
        account_id: int,
        aws_account_id: str,
        resource_id: str,
        region: str,
        status: Optional[str],
        metadata: Dict[str, Any],
        created_at: Optional[Any] = None,
    ) -> Optional[OptimizationFinding]:
        if (status or "").lower() not in ("completed", ""):
            return None

        age_days = self._calculate_age_days(created_at)
        if age_days is None or age_days < _OLD_SNAPSHOT_THRESHOLD_DAYS:
            return None

        volume_size_gb = metadata.get("volume_size_gb")
        volume_id = metadata.get("volume_id")
        description = metadata.get("description", "")

        # Estimate monthly storage cost
        estimated_savings: Optional[Decimal] = None
        if volume_size_gb:
            estimated_savings = Decimal(str(volume_size_gb)) * _SNAPSHOT_COST_PER_GB_MONTH

        severity = FindingSeverity.LOW
        if age_days > 365:
            severity = FindingSeverity.MEDIUM

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.EBS_SNAPSHOT.value,
            service="ebs",
            region=region,
            rule_id=RULE_ID,
            title="Old EBS snapshot",
            severity=severity,
            reason=(
                f"EBS snapshot {resource_id} is {age_days} days old "
                f"(threshold: {_OLD_SNAPSHOT_THRESHOLD_DAYS} days). "
                + (f"It is {volume_size_gb} GB in size." if volume_size_gb else "")
            ),
            evidence={
                "snapshot_id": resource_id,
                "age_days": age_days,
                "age_threshold_days": _OLD_SNAPSHOT_THRESHOLD_DAYS,
                "volume_id": volume_id,
                "volume_size_gb": volume_size_gb,
                "description": description,
                "status": status,
                "storage_cost_per_gb_month": str(_SNAPSHOT_COST_PER_GB_MONTH),
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                "Review whether this snapshot is still needed for recovery or compliance. "
                "If not required, delete it to reduce EBS snapshot storage costs. "
                "Ensure a current snapshot exists before deleting older ones."
            ),
            estimated_monthly_savings=estimated_savings,
            currency="USD",
        )

    @staticmethod
    def _calculate_age_days(created_at: Any) -> Optional[int]:
        if created_at is None:
            return None
        try:
            if isinstance(created_at, datetime):
                dt = created_at
            else:
                raw = str(created_at).replace("Z", "+00:00")
                dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (datetime.now(tz=timezone.utc) - dt).days
        except Exception:
            return None
