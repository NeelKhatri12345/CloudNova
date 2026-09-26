"""
Stopped EC2 instance with attached EBS volumes rule.

Detects stopped EC2 instances that still have EBS volumes attached,
incurring ongoing storage costs.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import ResourceIntelligenceRecord
from app.services.optimization.rules.base import build_finding

RULE_ID = "ec2_stopped_with_ebs"


class Ec2StoppedWithEbsRule:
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
        if status != "stopped":
            return None

        instance_type = record.metadata.get("instance_type")
        launch_time = record.metadata.get("launch_time") or record.metadata.get("LaunchTime")

        # Require confirmed EBS attachment evidence.
        # attached_volume_count is populated by EC2Collector from BlockDeviceMappings.
        # Fail closed: if the field is absent (pre-fix inventory), do not generate a
        # potentially false finding.
        attached_volume_count = record.metadata.get("attached_volume_count")
        attached_volume_ids = record.metadata.get("attached_volume_ids", [])
        if attached_volume_count is None:
            # Metadata predates this fix — cannot confirm EBS attachment.
            return None
        if attached_volume_count == 0:
            # Stopped instance with no attached EBS volumes — nothing to flag.
            return None

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="Stopped EC2 with attached EBS volumes",
            severity=FindingSeverity.MEDIUM,
            reason=(
                f"This EC2 instance is stopped but has {attached_volume_count} EBS "
                f"volume(s) still attached. EBS storage costs continue even when the "
                "instance is stopped."
            ),
            evidence={
                "status": record.status,
                "instance_type": instance_type,
                "launch_time": str(launch_time) if launch_time else None,
                "region": record.region,
                "attached_volume_count": attached_volume_count,
                "attached_volume_ids": attached_volume_ids,
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                "Review whether this instance is needed. "
                "If not, detach and delete unused EBS volumes before terminating the instance. "
                "Do not delete volumes without creating a snapshot if data recovery may be needed."
            ),
        )
