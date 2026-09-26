"""
S3 lifecycle opportunity rule.

Only fires when inventory metadata explicitly indicates missing lifecycle
configuration. Never infers access patterns or storage classes.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "s3_lifecycle_opportunity"


def _lifecycle_evidence(metadata: Dict[str, Any]) -> Optional[str]:
    """Return evidence kind when metadata supports a conclusion."""
    if metadata.get("has_lifecycle_rules") is False:
        return "has_lifecycle_rules_false"

    rule_count = metadata.get("lifecycle_rule_count")
    if rule_count is not None and int(rule_count) == 0:
        return "lifecycle_rule_count_zero"

    lifecycle_status = metadata.get("lifecycle_status")
    if isinstance(lifecycle_status, str) and lifecycle_status.lower() == "none":
        return "lifecycle_status_none"

    return None


class S3LifecycleRule:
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
    ) -> Optional[OptimizationFinding]:
        meta = metadata or {}
        evidence_kind = _lifecycle_evidence(meta)
        if evidence_kind is None:
            if meta.get("lifecycle_metadata_status") == "unavailable":
                return build_inventory_finding(
                    account_id=account_id,
                    aws_account_id=aws_account_id,
                    resource_id=resource_id,
                    resource_type=ResourceType.S3_BUCKET.value,
                    service="s3",
                    region=region,
                    rule_id=RULE_ID,
                    title="S3 lifecycle analysis incomplete",
                    severity=FindingSeverity.INFO,
                    reason="Lifecycle configuration could not be collected for this bucket.",
                    evidence={"lifecycle_metadata_status": "unavailable"},
                    confidence=FindingConfidence.INSUFFICIENT_DATA,
                    recommended_action=(
                        "Retry inventory sync with S3 lifecycle permissions before "
                        "recommending lifecycle policies."
                    ),
                )
            return None

        evidence: Dict[str, Any]
        if evidence_kind == "has_lifecycle_rules_false":
            evidence = {"has_lifecycle_rules": False}
        elif evidence_kind == "lifecycle_rule_count_zero":
            evidence = {"lifecycle_rule_count": 0}
        else:
            evidence = {"lifecycle_status": meta.get("lifecycle_status")}

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.S3_BUCKET.value,
            service="s3",
            region=region,
            rule_id=RULE_ID,
            title="S3 lifecycle policy opportunity",
            severity=FindingSeverity.LOW,
            reason="Bucket has no lifecycle rules according to inventory metadata.",
            evidence=evidence,
            confidence=FindingConfidence.MEDIUM,
            recommended_action=(
                "Define lifecycle transitions or expirations based on confirmed "
                "retention and access requirements."
            ),
            estimated_monthly_savings=None,
            currency=None,
        )
