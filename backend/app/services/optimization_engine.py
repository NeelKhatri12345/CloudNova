"""
OptimizationEngine — deterministic rule-based optimization analysis.

Builds on ``ResourceIntelligenceService`` for EC2/EBS intelligence input and
queries inventory directly for S3 lifecycle rules.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional, Sequence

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
    EbsGp2ToGp3Rule,
    EbsUnattachedRule,
    Ec2IdleRule,
    S3LifecycleRule,
)
from app.services.resource_intelligence_service import ResourceIntelligenceService

logger = get_logger(__name__)

_INTELLIGENCE_RULES = (
    Ec2IdleRule(),
    EbsUnattachedRule(),
    EbsGp2ToGp3Rule(),
)

_SEVERITY_ORDER = {
    FindingSeverity.CRITICAL: 0,
    FindingSeverity.HIGH: 1,
    FindingSeverity.MEDIUM: 2,
    FindingSeverity.LOW: 3,
    FindingSeverity.INFO: 4,
}


class OptimizationEngine:
    """Run deterministic optimization rules over resource intelligence."""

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
    ) -> OptimizationFindingsResponse:
        account = await resolve_metrics_account(
            self.intelligence.accounts_repo, user_id, account_id,
        )

        findings: List[OptimizationFinding] = []

        run_intelligence = resource_type is None or resource_type != ResourceType.S3_BUCKET.value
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

        run_s3 = resource_type is None or resource_type == ResourceType.S3_BUCKET.value
        if run_s3 and (service is None or service == "s3"):
            s3_findings = await self._evaluate_s3_buckets(
                account.id,
                account.aws_account_id,
                region=region,
            )
            findings.extend(s3_findings)

        filtered = self._apply_filters(
            findings,
            resource_type=resource_type,
            service=service,
            region=region,
            severity=severity,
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
            finding = rule.evaluate(
                record,
                cost_start_date=cost_start_date,
                cost_end_date=cost_end_date,
            )
            if finding is not None:
                results.append(finding)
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

    @staticmethod
    def _apply_filters(
        findings: Sequence[OptimizationFinding],
        *,
        resource_type: Optional[str],
        service: Optional[str],
        region: Optional[str],
        severity: Optional[FindingSeverity],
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
            filtered.append(finding)
        return filtered
