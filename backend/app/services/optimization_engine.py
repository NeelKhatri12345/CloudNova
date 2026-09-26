"""
OptimizationEngine — deterministic rule-based optimization analysis.

Builds on ``ResourceIntelligenceService`` for EC2/EBS/RDS/Lambda intelligence
and queries inventory directly for all other resource types.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.inventory_repository import CloudResourceRepository
from app.schemas.inventory import ResourceType
from app.schemas.optimization import (
    FindingSeverity,
    OptimizationFinding,
    OptimizationFindingsResponse,
)
from app.schemas.resource_intelligence import ResourceIntelligenceRecord
from app.services.cloudwatch_metrics_support import resolve_metrics_account
from app.services.optimization.rules import (
    # EC2
    Ec2IdleRule,
    Ec2StoppedWithEbsRule,
    # EBS
    EbsUnattachedRule,
    EbsGp2ToGp3Rule,
    EBSOldSnapshotRule,
    # S3
    S3LifecycleRule,
    # RDS / Aurora
    RdsIdleRule,
    AuroraIdleRule,
    # Lambda
    LambdaLowInvocationRule,
    LambdaMemoryRightsizingRule,
    # DynamoDB
    DynamoDBOverprovisionedRule,
    # Networking
    EIPUnassociatedRule,
    NatLowUtilizationRule,
    ELBLowUtilizationRule,
    # ECR
    ECROldImagesRule,
    # CloudWatch Logs
    CloudWatchLogRetentionNotSetRule,
    CloudWatchLogRetentionExcessiveRule,
    # OpenSearch
    OpenSearchLowUtilizationRule,
)
from app.services.resource_intelligence_service import ResourceIntelligenceService

logger = get_logger(__name__)

# Rules that operate on ResourceIntelligenceRecord (have CloudWatch metrics)
_INTELLIGENCE_RULES = (
    Ec2IdleRule(),
    Ec2StoppedWithEbsRule(),
    EbsUnattachedRule(),
    EbsGp2ToGp3Rule(),
    RdsIdleRule(),
    AuroraIdleRule(),
    LambdaLowInvocationRule(),
    LambdaMemoryRightsizingRule(),
    DynamoDBOverprovisionedRule(),
)

# Inventory-only rules: resource_type → rule instance(s)
# Each rule must implement evaluate_inventory(account_id, aws_account_id, resource_id, region,
# status, metadata)
_EIP_RULE = EIPUnassociatedRule()
_NAT_RULE = NatLowUtilizationRule()
_ELB_RULE = ELBLowUtilizationRule()
_ECR_RULE = ECROldImagesRule()
_CW_RETENTION_RULE = CloudWatchLogRetentionNotSetRule()
_CW_EXCESSIVE_RULE = CloudWatchLogRetentionExcessiveRule()
_OPENSEARCH_RULE = OpenSearchLowUtilizationRule()
_EBS_SNAPSHOT_RULE = EBSOldSnapshotRule()

# Mapping: resource_type_value → list of inventory rule instances
_INVENTORY_RULES: Dict[str, List[Any]] = {
    ResourceType.ELASTIC_IP.value: [_EIP_RULE],
    ResourceType.NAT_GATEWAY.value: [_NAT_RULE],
    ResourceType.LOAD_BALANCER.value: [_ELB_RULE],
    ResourceType.ECR_REPOSITORY.value: [_ECR_RULE],
    ResourceType.CLOUDWATCH_LOG_GROUP.value: [_CW_RETENTION_RULE, _CW_EXCESSIVE_RULE],
    ResourceType.OPENSEARCH_DOMAIN.value: [_OPENSEARCH_RULE],
    ResourceType.EBS_SNAPSHOT.value: [_EBS_SNAPSHOT_RULE],
}

_SEVERITY_ORDER = {
    FindingSeverity.CRITICAL: 0,
    FindingSeverity.HIGH: 1,
    FindingSeverity.MEDIUM: 2,
    FindingSeverity.LOW: 3,
    FindingSeverity.INFO: 4,
}


class OptimizationEngine:
    """Run deterministic, evidence-based optimization rules over resource intelligence."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.intelligence = ResourceIntelligenceService(session)
        self.inventory_repo = CloudResourceRepository(session)
        self.intelligence_rules = _INTELLIGENCE_RULES
        self.s3_lifecycle_rule = S3LifecycleRule()

    async def get_findings(
        self,
        user_id: int,
        account_id: int,
        *,
        cost_start_date: date,
        cost_end_date: date,
        metrics_start_time: datetime,
        metrics_end_time: datetime,
        resource_type: Optional[str] = None,
        service: Optional[str] = None,
        region: Optional[str] = None,
        severity: Optional[FindingSeverity] = None,
        rule_id: Optional[str] = None,
    ) -> OptimizationFindingsResponse:
        account = await resolve_metrics_account(
            self.intelligence.accounts_repo,
            user_id,
            account_id,
        )

        findings: List[OptimizationFinding] = []

        # --- Intelligence-based rules (EC2, EBS, RDS, Lambda, DynamoDB) ---
        _intelligence_resource_types = frozenset(
            {
                ResourceType.EC2_INSTANCE.value,
                ResourceType.EBS_VOLUME.value,
                ResourceType.RDS_INSTANCE.value,
                ResourceType.RDS_CLUSTER.value,
                ResourceType.LAMBDA_FUNCTION.value,
                ResourceType.DYNAMODB_TABLE.value,
            }
        )
        run_intelligence = resource_type is None or resource_type in _intelligence_resource_types
        if run_intelligence:
            intel = await self.intelligence.get_resources(
                user_id,
                account_id,
                cost_start_date=cost_start_date,
                cost_end_date=cost_end_date,
                metrics_start_time=metrics_start_time,
                metrics_end_time=metrics_end_time,
                resource_type=resource_type,
                service=service,
                region=region,
            )
            for record in intel.resources:
                findings.extend(
                    self._evaluate_record(
                        record,
                        cost_start_date=cost_start_date,
                        cost_end_date=cost_end_date,
                    )
                )

        # --- S3 inventory rule ---
        run_s3 = resource_type is None or resource_type == ResourceType.S3_BUCKET.value
        if run_s3 and (service is None or service == "s3"):
            s3_findings = await self._evaluate_s3_buckets(
                account.id,
                account.aws_account_id,
                region=region,
            )
            findings.extend(s3_findings)

        # --- Inventory-based rules for other resource types ---
        findings.extend(
            await self._evaluate_inventory_rules(
                account.id,
                account.aws_account_id,
                resource_type=resource_type,
                region=region,
            )
        )

        filtered = self._apply_filters(
            findings,
            resource_type=resource_type,
            service=service,
            region=region,
            severity=severity,
            rule_id=rule_id,
        )
        filtered.sort(
            key=lambda f: (
                _SEVERITY_ORDER.get(f.severity, 99),
                f.rule_id,
                f.resource_id,
            )
        )

        logger.info(
            "[optimization] account=%s findings=%d filtered=%d",
            account.aws_account_id,
            len(findings),
            len(filtered),
        )

        return OptimizationFindingsResponse(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            cost_start_date=cost_start_date,
            cost_end_date=cost_end_date,
            metrics_start_time=metrics_start_time,
            metrics_end_time=metrics_end_time,
            findings=filtered,
            total=len(filtered),
        )

    def _evaluate_record(
        self,
        record: ResourceIntelligenceRecord,
        *,
        cost_start_date: date,
        cost_end_date: date,
    ) -> List[OptimizationFinding]:
        results: List[OptimizationFinding] = []
        for rule in self.intelligence_rules:
            try:
                finding = rule.evaluate(
                    record,
                    cost_start_date=cost_start_date,
                    cost_end_date=cost_end_date,
                )
                if finding is not None:
                    results.append(finding)
            except Exception as exc:
                logger.warning(
                    "[optimization] rule %s failed for %s: %s",
                    getattr(rule, "rule_id", "unknown"),
                    record.resource_id,
                    exc,
                )
        return results

    async def _evaluate_s3_buckets(
        self,
        account_db_id: int,
        aws_account_id: str,
        *,
        region: Optional[str],
    ) -> List[OptimizationFinding]:
        buckets = await self.inventory_repo.list_by_account(
            account_db_id,
            resource_type=ResourceType.S3_BUCKET.value,
            region=region,
        )
        findings: List[OptimizationFinding] = []
        for bucket in buckets:
            metadata = dict(bucket.resource_metadata or {})
            if metadata.get("is_default") or metadata.get("is_aws_managed"):
                continue
            finding = self.s3_lifecycle_rule.evaluate_inventory(
                account_id=account_db_id,
                aws_account_id=aws_account_id,
                resource_id=bucket.resource_id,
                region=bucket.region,
                status=bucket.status,
                metadata=metadata,
            )
            if finding is not None:
                findings.append(finding)
        return findings

    async def _evaluate_inventory_rules(
        self,
        account_db_id: int,
        aws_account_id: str,
        *,
        resource_type: Optional[str],
        region: Optional[str],
    ) -> List[OptimizationFinding]:
        """Run inventory-based rules for resource types not covered by intelligence service."""
        findings: List[OptimizationFinding] = []

        # Determine which resource types to evaluate
        types_to_evaluate = (
            list(_INVENTORY_RULES.keys())
            if resource_type is None
            else ([resource_type] if resource_type in _INVENTORY_RULES else [])
        )

        for rt in types_to_evaluate:
            rules = _INVENTORY_RULES.get(rt, [])
            if not rules:
                continue
            try:
                resources = await self.inventory_repo.list_by_account(
                    account_db_id,
                    resource_type=rt,
                    region=region,
                )
            except Exception as exc:
                logger.warning("[optimization] inventory query failed for %s: %s", rt, exc)
                continue

            for resource in resources:
                metadata = dict(resource.resource_metadata or {})
                if metadata.get("is_default") or metadata.get("is_aws_managed"):
                    continue
                for rule in rules:
                    try:
                        # EBS snapshots need the actual AWS creation timestamp.
                        # The collector stores it as metadata["start_time"]; fall
                        # back to discovered_at only when the field is absent (e.g.
                        # resources collected before this fix was deployed).
                        if rt == ResourceType.EBS_SNAPSHOT.value:
                            snap_created_at = metadata.get("start_time") or resource.discovered_at
                            finding = rule.evaluate_inventory(
                                account_id=account_db_id,
                                aws_account_id=aws_account_id,
                                resource_id=resource.resource_id,
                                region=resource.region,
                                status=resource.status,
                                metadata=metadata,
                                created_at=snap_created_at,
                            )
                        else:
                            finding = rule.evaluate_inventory(
                                account_id=account_db_id,
                                aws_account_id=aws_account_id,
                                resource_id=resource.resource_id,
                                region=resource.region,
                                status=resource.status,
                                metadata=metadata,
                            )
                        if finding is not None:
                            findings.append(finding)
                    except Exception as exc:
                        logger.warning(
                            "[optimization] rule %s failed for %s/%s: %s",
                            getattr(rule, "rule_id", "unknown"),
                            rt,
                            resource.resource_id,
                            exc,
                        )
        return findings

    @staticmethod
    def _apply_filters(
        findings: Sequence[OptimizationFinding],
        *,
        resource_type: Optional[str],
        service: Optional[str],
        region: Optional[str],
        severity: Optional[FindingSeverity],
        rule_id: Optional[str] = None,
    ) -> List[OptimizationFinding]:
        filtered: List[OptimizationFinding] = []
        for finding in findings:
            if resource_type is not None and finding.resource_type != resource_type:
                continue
            if service is not None and finding.service != service:
                continue
            if region is not None and finding.region != region:
                continue
            if severity is not None and finding.severity != severity:
                continue
            if rule_id is not None and finding.rule_id != rule_id:
                continue
            filtered.append(finding)
        return filtered
