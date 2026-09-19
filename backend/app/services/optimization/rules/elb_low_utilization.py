"""
ELB / ALB / NLB low utilization rule.

Evidence: base monthly cost signal from inventory metadata.
This is a review recommendation — NOT an automatic deletion.

Future enhancement: integrate cloudwatch:GetMetricStatistics for RequestCount /
ProcessedBytes to provide stronger utilization evidence.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "elb_low_utilization"

# Minimum monthly cost for the finding to be generated.
# ELB_RECOMMENDATION_MIN_MONTHLY_COST — only flag load balancers with a confirmed
# cost signal above this threshold. Suppresses cases where the cost estimate is
# missing or zero (i.e. cost is unavailable).
ELB_RECOMMENDATION_MIN_MONTHLY_COST: float = 1.0


class ELBLowUtilizationRule:
    """
    Flags load balancers in 'active' state that have a confirmed cost signal.

    Requires ``estimated_monthly_cost_usd`` to be present in resource metadata
    (populated by LoadBalancerCollector) and above the minimum threshold. Without
    a cost signal no recommendation is generated, because there is no evidence
    of actual cost impact.

    Future enhancement: add CloudWatch RequestCount / ProcessedBytes metrics to
    provide stronger utilization evidence.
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
        if (status or "").lower() not in ("active",):
            return None

        # Require a cost signal.  Do NOT substitute zero when the field is absent —
        # absent cost means cost is genuinely unknown.
        estimated_cost = metadata.get("estimated_monthly_cost_usd")
        if estimated_cost is None:
            return None
        if float(estimated_cost) < ELB_RECOMMENDATION_MIN_MONTHLY_COST:
            return None

        lb_type = metadata.get("type", "application")  # application | network | gateway
        lb_scheme = metadata.get("scheme", "")
        dns_name = metadata.get("dns_name", "")

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.LOAD_BALANCER.value,
            service="networking",
            region=region,
            rule_id=RULE_ID,
            title="Load balancer utilization review",
            severity=FindingSeverity.LOW,
            reason=(
                f"{(lb_type or 'application').upper()} load balancer is active and incurs "
                f"a base charge of ~${float(estimated_cost):.2f}/month regardless of traffic."
            ),
            evidence={
                "status": status,
                "type": lb_type,
                "scheme": lb_scheme,
                "dns_name": dns_name,
                "estimated_monthly_cost_usd": float(estimated_cost),
                "note": (
                    "Base charge only. Review CloudWatch RequestCount and ProcessedBytes "
                    "to determine actual utilization."
                ),
            },
            confidence=FindingConfidence.LOW,
            recommended_action=(
                "Review CloudWatch RequestCount and ProcessedBytes for this load balancer. "
                "If it serves no traffic, verify target group associations and consider "
                "deleting it if confirmed unused. Do not delete without checking all target groups."
            ),
        )
