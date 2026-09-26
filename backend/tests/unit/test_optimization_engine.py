"""Unit tests for OptimizationEngine and individual rules."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.schemas.cost_correlation import CostAttributionLevel
from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import (
    DataSourceStatus,
    IntelligenceMetricPoint,
    ResourceCostIntelligence,
    ResourceIntelligenceRecord,
    ResourceIntelligenceResponse,
    ResourceMetricsIntelligence,
)
from app.services.optimization.rules.ec2_idle import Ec2IdleRule
from app.services.optimization.rules.ebs_gp2_to_gp3 import EbsGp2ToGp3Rule
from app.services.optimization.rules.ebs_unattached import EbsUnattachedRule
from app.services.optimization.rules.s3_lifecycle import S3LifecycleRule
from app.services.optimization_engine import OptimizationEngine

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7
_COST_START = date(2026, 7, 1)
_COST_END = date(2026, 7, 31)
_METRICS_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_METRICS_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _mock_account():
    account = MagicMock()
    account.id = _ACCOUNT_DB_ID
    account.aws_account_id = _AWS_ACCOUNT_ID
    account.is_active = True
    return account


def _intel_record(
    *,
    resource_id: str = "i-abc",
    resource_type: str = ResourceType.EC2_INSTANCE.value,
    service: str = "ec2",
    region: str = "us-east-1",
    status: str = "running",
    metadata: dict | None = None,
    cost: Decimal | None = None,
    metrics: ResourceMetricsIntelligence | None = None,
) -> ResourceIntelligenceRecord:
    return ResourceIntelligenceRecord(
        account_id=_ACCOUNT_DB_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        resource_id=resource_id,
        resource_type=resource_type,
        service=service,
        region=region,
        status=status,
        metadata=metadata or {"billable": True},
        cost=cost,
        currency="USD" if cost is not None else None,
        cost_attribution=(
            CostAttributionLevel.SERVICE_REGION_ALLOCATED
            if cost is not None
            else CostAttributionLevel.NONE
        ),
        cost_detail=ResourceCostIntelligence(
            status=DataSourceStatus.AVAILABLE,
            cost=cost,
            currency="USD" if cost is not None else None,
            attribution=(
                CostAttributionLevel.SERVICE_REGION_ALLOCATED
                if cost is not None
                else CostAttributionLevel.NONE
            ),
        ),
        metrics=metrics or ResourceMetricsIntelligence(status=DataSourceStatus.AVAILABLE),
    )


def _cpu_metrics(values: list[str]) -> ResourceMetricsIntelligence:
    records = [
        IntelligenceMetricPoint(
            metric_name="CPUUtilization",
            timestamp=_METRICS_START,
            value=Decimal(v),
            unit="Percent",
            statistic="Average",
        )
        for v in values
    ]
    return ResourceMetricsIntelligence(
        status=DataSourceStatus.AVAILABLE,
        records=records,
        metrics_with_data=["CPUUtilization"],
    )


class TestEc2IdleRule:
    def test_positive_low_cpu_finding(self):
        rule = Ec2IdleRule()
        record = _intel_record(
            metrics=_cpu_metrics(["2", "3", "4", "5", "2", "3"]),
            cost=Decimal("31.00"),
        )
        finding = rule.evaluate(
            record,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
        )
        assert finding is not None
        assert finding.rule_id == "ec2_idle_underutilized"
        assert finding.confidence in {FindingConfidence.MEDIUM, FindingConfidence.HIGH}
        assert finding.estimated_monthly_savings == Decimal("31.00")

    def test_negative_high_cpu_no_finding(self):
        rule = Ec2IdleRule()
        record = _intel_record(metrics=_cpu_metrics(["40"] * 8))
        assert (
            rule.evaluate(
                record,
                cost_start_date=_COST_START,
                cost_end_date=_COST_END,
            )
            is None
        )

    def test_insufficient_data_when_metrics_unavailable(self):
        rule = Ec2IdleRule()
        record = _intel_record(
            metrics=ResourceMetricsIntelligence(
                status=DataSourceStatus.UNAVAILABLE,
                error="CloudWatch API error",
            ),
        )
        finding = rule.evaluate(
            record,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
        )
        assert finding is not None
        assert finding.confidence == FindingConfidence.INSUFFICIENT_DATA


class TestEbsUnattachedRule:
    def test_positive_unattached_volume(self):
        rule = EbsUnattachedRule()
        record = _intel_record(
            resource_id="vol-1",
            resource_type=ResourceType.EBS_VOLUME.value,
            service="ebs",
            status="available",
            metadata={"attached_to": None, "size_gb": 100},
            cost=Decimal("15.00"),
        )
        finding = rule.evaluate(
            record,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
        )
        assert finding is not None
        assert finding.rule_id == "ebs_unattached"
        assert finding.estimated_monthly_savings == Decimal("15.00")

    def test_negative_attached_volume(self):
        rule = EbsUnattachedRule()
        record = _intel_record(
            resource_id="vol-2",
            resource_type=ResourceType.EBS_VOLUME.value,
            service="ebs",
            status="in-use",
            metadata={"attached_to": "i-abc"},
        )
        assert (
            rule.evaluate(
                record,
                cost_start_date=_COST_START,
                cost_end_date=_COST_END,
            )
            is None
        )


class TestEbsGp2ToGp3Rule:
    def test_positive_with_cost_based_savings(self):
        rule = EbsGp2ToGp3Rule()
        record = _intel_record(
            resource_id="vol-gp2",
            resource_type=ResourceType.EBS_VOLUME.value,
            service="ebs",
            status="in-use",
            metadata={"volume_type": "gp2", "size_gb": 500},
            cost=Decimal("50.00"),
        )
        finding = rule.evaluate(
            record,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
        )
        assert finding is not None
        assert finding.estimated_monthly_savings == Decimal("10.00")

    def test_positive_without_cost_has_null_savings(self):
        rule = EbsGp2ToGp3Rule()
        record = _intel_record(
            resource_id="vol-gp2",
            resource_type=ResourceType.EBS_VOLUME.value,
            service="ebs",
            metadata={"volume_type": "gp2"},
        )
        finding = rule.evaluate(
            record,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
        )
        assert finding is not None
        assert finding.estimated_monthly_savings is None

    def test_negative_gp3_volume(self):
        rule = EbsGp2ToGp3Rule()
        record = _intel_record(
            resource_id="vol-gp3",
            resource_type=ResourceType.EBS_VOLUME.value,
            service="ebs",
            metadata={"volume_type": "gp3"},
        )
        assert (
            rule.evaluate(
                record,
                cost_start_date=_COST_START,
                cost_end_date=_COST_END,
            )
            is None
        )


class TestS3LifecycleRule:
    def test_positive_when_metadata_shows_no_rules(self):
        rule = S3LifecycleRule()
        finding = rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="my-bucket",
            region="us-east-1",
            status="available",
            metadata={"has_lifecycle_rules": False},
        )
        assert finding is not None
        assert finding.rule_id == "s3_lifecycle_opportunity"
        assert finding.estimated_monthly_savings is None

    def test_negative_when_no_lifecycle_metadata(self):
        rule = S3LifecycleRule()
        assert (
            rule.evaluate_inventory(
                account_id=_ACCOUNT_DB_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                resource_id="my-bucket",
                region="us-east-1",
                status="available",
                metadata={},
            )
            is None
        )

    def test_insufficient_data_when_collection_failed(self):
        rule = S3LifecycleRule()
        finding = rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="my-bucket",
            region="us-east-1",
            status="available",
            metadata={"lifecycle_metadata_status": "unavailable"},
        )
        assert finding is not None
        assert finding.confidence == FindingConfidence.INSUFFICIENT_DATA


@pytest.fixture()
def engine():
    eng = OptimizationEngine(MagicMock())
    eng.intelligence = MagicMock()
    eng.intelligence.accounts_repo = MagicMock()
    eng.intelligence.accounts_repo.get_by_id_for_user = AsyncMock(
        return_value=_mock_account(),
    )
    eng.inventory_repo = MagicMock()
    return eng


class TestOptimizationEngine:
    @pytest.mark.asyncio
    async def test_combines_intelligence_and_s3_findings(self, engine):
        ec2 = _intel_record(
            metrics=_cpu_metrics(["1", "2", "1", "2", "1", "2"]),
            cost=Decimal("31.00"),
        )
        engine.intelligence.get_resources = AsyncMock(
            return_value=ResourceIntelligenceResponse(
                account_id=_ACCOUNT_DB_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                cost_start_date=_COST_START,
                cost_end_date=_COST_END,
                metrics_start_time=_METRICS_START,
                metrics_end_time=_METRICS_END,
                resources=[ec2],
                total=1,
            )
        )
        bucket = MagicMock()
        bucket.resource_id = "logs-bucket"
        bucket.region = "us-east-1"
        bucket.status = "available"
        bucket.resource_metadata = {"has_lifecycle_rules": False}
        engine.inventory_repo.list_by_account = AsyncMock(return_value=[bucket])

        result = await engine.get_findings(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.total >= 2
        rule_ids = {f.rule_id for f in result.findings}
        assert "ec2_idle_underutilized" in rule_ids
        assert "s3_lifecycle_opportunity" in rule_ids

    @pytest.mark.asyncio
    async def test_severity_filter(self, engine):
        ec2 = _intel_record(
            metrics=_cpu_metrics(["1", "2", "1", "2", "1", "2"]),
            cost=Decimal("31.00"),
        )
        engine.intelligence.get_resources = AsyncMock(
            return_value=ResourceIntelligenceResponse(
                account_id=_ACCOUNT_DB_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                cost_start_date=_COST_START,
                cost_end_date=_COST_END,
                metrics_start_time=_METRICS_START,
                metrics_end_time=_METRICS_END,
                resources=[ec2],
                total=1,
            )
        )
        engine.inventory_repo.list_by_account = AsyncMock(return_value=[])

        result = await engine.get_findings(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
            severity=FindingSeverity.MEDIUM,
        )

        assert all(f.severity == FindingSeverity.MEDIUM for f in result.findings)
