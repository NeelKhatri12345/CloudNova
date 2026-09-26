"""
Unattached EBS volume rule.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import ResourceIntelligenceRecord
from app.services.optimization.rules.base import (
    build_finding,
    monthly_savings_from_record,
)

RULE_ID = "ebs_unattached"


def _is_unattached(record: ResourceIntelligenceRecord) -> bool:
    status = (record.status or "").lower()
    metadata = record.metadata or {}
    attached_to = metadata.get("attached_to")
    if status == "available":
        return True
    return attached_to is None and status in {"available", "creating", ""}


class EbsUnattachedRule:
    rule_id = RULE_ID

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        return record.resource_type == ResourceType.EBS_VOLUME.value

    def evaluate(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> Optional[object]:
        if not self.applies_to(record) or not _is_unattached(record):
            return None

        monthly_savings, currency = monthly_savings_from_record(
            record,
            cost_start_date,
            cost_end_date,
        )
        confidence = (
            FindingConfidence.HIGH if monthly_savings is not None else FindingConfidence.MEDIUM
        )

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="Unattached EBS volume",
            severity=FindingSeverity.HIGH,
            reason="EBS volume is not attached to any EC2 instance.",
            evidence={
                "status": record.status,
                "attached_to": record.metadata.get("attached_to"),
                "size_gb": record.metadata.get("size_gb"),
                "volume_type": record.metadata.get("volume_type"),
                "availability_zone": record.metadata.get("availability_zone"),
            },
            confidence=confidence,
            recommended_action=(
                "Snapshot if needed, then delete the unused volume to eliminate storage cost."
            ),
            estimated_monthly_savings=monthly_savings,
            currency=currency,
        )
