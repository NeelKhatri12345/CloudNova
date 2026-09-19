"""
NAT Gateway low utilization rule.

Evidence: base monthly cost signal from inventory metadata.
This is an architecture/cost review recommendation — NOT an automatic deletion.

Future enhancement: integrate cloudwatch:GetMetricStatistics for BytesInFromSource /
BytesOutToDestination to provide stronger utilization evidence.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "nat_gateway_low_utilization"

# Minimum monthly cost for the finding to be generated.
# NAT_GATEWAY_RECOMMENDATION_MIN_MONTHLY_COST — only flag gateways with a confirmed
# cost signal above this threshold. Keeps findings meaningful and suppresses cases
# where the cost estimate is missing or zero (i.e. cost is unavailable).
NAT_GATEWAY_RECOMMENDATION_MIN_MONTHLY_COST: float = 1.0


class NatLowUtilizationRule:
    """
    Flags NAT Gateways in 'available' state that have a confirmed cost signal.

    Requires ``estimated_monthly_cost_usd`` to be present in resource metadata
    (populated by NatGatewayCollector) and above the minimum threshold. Without
    a cost signal no recommendation is generated, because there is no evidence
    of actual cost impact.

    Future enhancement: add CloudWatch BytesInFromSource / BytesOutToDestination
    metrics to provide stronger utilization evidence.
    """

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
        if (status or "").lower() != "available":
            return None

        # Require a cost signal.  Do NOT substitute zero when the field is absent —
        # absent cost means cost is genuinely unknown.
        estimated_cost = metadata.get("estimated_monthly_cost_usd")
        if estimated_cost is None:
            return None
        if float(estimated_cost) < NAT_GATEWAY_RECOMMENDATION_MIN_MONTHLY_COST:
            return None

        connectivity_type = metadata.get("connectivity_type", "public")
        vpc_id = metadata.get("vpc_id", "")
        subnet_id = metadata.get("subnet_id", "")

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.NAT_GATEWAY.value,
            service="networking",
            region=region,
            rule_id=RULE_ID,
            title="NAT Gateway cost review",
            severity=FindingSeverity.LOW,
            reason=(
                f"NAT Gateway {resource_id} is active and incurs a minimum charge "
                f"of ~${float(estimated_cost):.2f}/month regardless of usage, "
                "plus per-GB data processing charges."
            ),
            evidence={
                "status": status,
                "connectivity_type": connectivity_type,
                "vpc_id": vpc_id,
                "subnet_id": subnet_id,
                "estimated_monthly_cost_usd": float(estimated_cost),
                "note": (
                    "Base hourly cost only. Data processing charges are additional. "
                    "Review CloudWatch BytesInFromSource/BytesOutToDestination for actual usage."
                ),
            },
            confidence=FindingConfidence.LOW,
            recommended_action=(
                "Review actual traffic through this NAT Gateway using CloudWatch metrics. "
                "If traffic is minimal, consider consolidating NAT Gateways, using VPC endpoints "
                "for AWS services, or reviewing whether workloads require internet access. "
                "Do not delete without a thorough dependency review."
            ),
        )
