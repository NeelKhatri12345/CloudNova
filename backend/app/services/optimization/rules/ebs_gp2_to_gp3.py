"""
EBS gp2 → gp3 migration recommendation rule.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import ResourceIntelligenceRecord
from app.services.optimization.rules.base import (
    GP2_TO_GP3_SAVINGS_RATIO,
    build_finding,
    cost_available,
    extrapolate_monthly_savings,
)

RULE_ID = "ebs_gp2_to_gp3"


class EbsGp2ToGp3Rule:
    rule_id = RULE_ID

    def applies_to(self, record: ResourceIntelligenceRecord) -> bool:
        if record.resource_type != ResourceType.EBS_VOLUME.value:
            return False
        volume_type = (record.metadata or {}).get("volume_type")
        return (volume_type or "").lower() == "gp2"

    def evaluate(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> Optional[object]:
        if not self.applies_to(record):
            return None

        monthly_savings: Optional[Decimal] = None
        currency: Optional[str] = None
        confidence = FindingConfidence.MEDIUM

        if cost_available(record):
            window_monthly = extrapolate_monthly_savings(
                record.cost,
                cost_start_date,
                cost_end_date,
            )
            if window_monthly is not None:
                monthly_savings = (
                    window_monthly * GP2_TO_GP3_SAVINGS_RATIO
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                currency = record.currency
                confidence = FindingConfidence.MEDIUM

        return build_finding(
            record,
            rule_id=RULE_ID,
            title="EBS gp2 to gp3 migration opportunity",
            severity=FindingSeverity.LOW,
            reason="Volume uses gp2 storage; gp3 typically offers lower cost per GB.",
            evidence={
                "volume_type": record.metadata.get("volume_type"),
                "size_gb": record.metadata.get("size_gb"),
                "iops": record.metadata.get("iops"),
                "observed_window_cost": str(record.cost) if record.cost is not None else None,
                "savings_ratio_applied": str(GP2_TO_GP3_SAVINGS_RATIO),
                "savings_basis": (
                    "observed_correlated_cost"
                    if monthly_savings is not None
                    else "none"
                ),
            },
            confidence=confidence,
            recommended_action=(
                "Evaluate migrating the volume to gp3 and tune IOPS/throughput "
                "to match workload requirements."
            ),
            estimated_monthly_savings=monthly_savings,
            currency=currency,
        )
