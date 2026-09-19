"""
Unassociated Elastic IP address rule.

Detects EIPs that are allocated but not associated with any instance or
network interface. AWS charges for unassociated EIPs.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "elastic_ip_unassociated"

# AWS charges approximately $0.005/hour for unassociated EIPs (US East 1)
_EIP_HOURLY_COST_USD = 0.005
_EIP_MONTHLY_COST_USD = round(_EIP_HOURLY_COST_USD * 24 * 30, 2)


class EIPUnassociatedRule:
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
        if (status or "").lower() != "unassociated":
            return None

        public_ip = metadata.get("public_ip", "")
        instance_id = metadata.get("instance_id")
        network_interface_id = metadata.get("network_interface_id")

        if instance_id or network_interface_id:
            return None  # Has associations

        from decimal import Decimal
        estimated_savings = Decimal(str(_EIP_MONTHLY_COST_USD))

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.ELASTIC_IP.value,
            service="networking",
            region=region,
            rule_id=RULE_ID,
            title="Unassociated Elastic IP address",
            severity=FindingSeverity.HIGH,
            reason=(
                f"Elastic IP {public_ip or resource_id} is allocated but not associated "
                "with any EC2 instance or network interface. "
                "AWS charges for unassociated EIPs."
            ),
            evidence={
                "status": status,
                "public_ip": public_ip,
                "instance_id": instance_id,
                "network_interface_id": network_interface_id,
                "estimated_monthly_cost_usd": _EIP_MONTHLY_COST_USD,
                "note": "EIP cost estimate based on AWS standard rate ($0.005/hr unassociated).",
            },
            confidence=FindingConfidence.HIGH,
            recommended_action=(
                "Release this Elastic IP if it is no longer needed. "
                "If it is reserved for future use, associate it with an instance or "
                "a network interface to avoid charges."
            ),
            estimated_monthly_savings=estimated_savings,
            currency="USD",
        )
