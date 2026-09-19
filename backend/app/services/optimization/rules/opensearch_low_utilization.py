"""
OpenSearch / Elasticsearch low utilization rule.

Evidence: inventory metadata (instance count, instance type, storage).
CloudWatch metrics (CPU, JVM, SearchRate) would provide stronger evidence
but require an additional metrics pass — for now this is an inventory-based
review recommendation.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "opensearch_low_utilization"

# Domains with more instances than this are more expensive and worth flagging
_MULTI_INSTANCE_THRESHOLD = 1
# Volume sizes above this (GB per instance) are significant
_LARGE_VOLUME_GB_THRESHOLD = 100


class OpenSearchLowUtilizationRule:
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
        if (status or "").lower() not in ("active", ""):
            return None

        instance_count = metadata.get("instance_count", 1) or 1
        instance_type = metadata.get("instance_type", "")
        volume_size_gb = metadata.get("volume_size_gb")
        engine_version = metadata.get("engine_version", "")
        dedicated_master_enabled = metadata.get("dedicated_master_enabled", False)
        master_count = metadata.get("master_instance_count")
        total_nodes = instance_count + (master_count or 0 if dedicated_master_enabled else 0)

        # Only flag multi-instance domains (single-node dev domains are expected to be small)
        if instance_count <= _MULTI_INSTANCE_THRESHOLD and not dedicated_master_enabled:
            return None

        evidence = {
            "status": status,
            "instance_type": instance_type,
            "instance_count": instance_count,
            "dedicated_master_enabled": dedicated_master_enabled,
            "master_instance_type": metadata.get("master_instance_type"),
            "master_instance_count": master_count,
            "total_nodes": total_nodes,
            "volume_size_gb_per_node": volume_size_gb,
            "engine_version": engine_version,
            "note": (
                "Utilization data requires CloudWatch CPU, JVM pressure, and search rate metrics. "
                "This finding is based on cluster configuration only."
            ),
        }

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.OPENSEARCH_DOMAIN.value,
            service="opensearch",
            region=region,
            rule_id=RULE_ID,
            title="OpenSearch domain utilization review",
            severity=FindingSeverity.LOW,
            reason=(
                f"OpenSearch domain '{resource_id}' has {total_nodes} node(s) "
                f"({instance_type}) which may be over-provisioned for the workload. "
                "Review actual CPU, JVM memory pressure, and search activity."
            ),
            evidence=evidence,
            confidence=FindingConfidence.LOW,
            recommended_action=(
                "Review CloudWatch metrics: CPUUtilization, JVMMemoryPressure, "
                "SearchRate, and IndexingRate. "
                "If utilization is consistently low, consider downsizing instance types "
                "or reducing instance count. "
                "OpenSearch UltraWarm or Cold storage tiers may reduce cost for infrequently "
                "accessed data."
            ),
        )
