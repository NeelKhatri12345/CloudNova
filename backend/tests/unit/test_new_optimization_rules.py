"""
Unit tests for all new optimization rules added in the multi-service expansion.

Rules covered:
  - Ec2StoppedWithEbsRule
  - RdsIdleRule
  - AuroraIdleRule
  - LambdaLowInvocationRule / LambdaMemoryRightsizingRule
  - DynamoDBOverprovisionedRule
  - EIPUnassociatedRule
  - NatLowUtilizationRule
  - ELBLowUtilizationRule
  - ECROldImagesRule
  - CloudWatchLogRetentionNotSetRule / CloudWatchLogRetentionExcessiveRule
  - OpenSearchLowUtilizationRule
  - EBSOldSnapshotRule
  - IAMPermissionRegistry
"""

from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional


from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity
from app.schemas.resource_intelligence import (
    DataSourceStatus,
    IntelligenceMetricPoint,
    ResourceCostIntelligence,
    ResourceIntelligenceRecord,
    ResourceMetricsIntelligence,
)
from app.services.optimization.rules.ec2_stopped_ebs import Ec2StoppedWithEbsRule
from app.services.optimization.rules.rds_idle import RdsIdleRule
from app.services.optimization.rules.aurora_idle import AuroraIdleRule
from app.services.optimization.rules.lambda_utilization import (
    LambdaLowInvocationRule,
    LambdaMemoryRightsizingRule,
)
from app.services.optimization.rules.dynamodb_overprovisioned import DynamoDBOverprovisionedRule
from app.services.optimization.rules.eip_unassociated import EIPUnassociatedRule
from app.services.optimization.rules.nat_low_utilization import NatLowUtilizationRule
from app.services.optimization.rules.elb_low_utilization import ELBLowUtilizationRule
from app.services.optimization.rules.ecr_old_images import ECROldImagesRule
from app.services.optimization.rules.cloudwatch_log_retention import (
    CloudWatchLogRetentionNotSetRule,
    CloudWatchLogRetentionExcessiveRule,
)
from app.services.optimization.rules.opensearch_low_utilization import OpenSearchLowUtilizationRule
from app.services.optimization.rules.ebs_old_snapshot import EBSOldSnapshotRule
from app.services.optimization.iam_permission_registry import (
    get_rule_iam_metadata,
    get_all_rules,
    is_remediation_supported,
    get_required_permissions,
)

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_COST_START = date(2026, 7, 1)
_COST_END = date(2026, 7, 31)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _metric_points(
    name: str,
    values: List[float],
    statistic: str = "Average",
) -> List[IntelligenceMetricPoint]:
    base = datetime(2026, 7, 1, tzinfo=timezone.utc)
    return [
        IntelligenceMetricPoint(
            metric_name=name,
            timestamp=base + timedelta(hours=i * 4),
            value=Decimal(str(v)),
            unit="Percent",
            statistic=statistic,
        )
        for i, v in enumerate(values)
    ]


def _metrics_with(points: List[IntelligenceMetricPoint]) -> ResourceMetricsIntelligence:
    with_data = list({p.metric_name for p in points if p.value is not None})
    return ResourceMetricsIntelligence(
        status=DataSourceStatus.AVAILABLE,
        records=points,
        metrics_with_data=with_data,
        metrics_without_data=[],
    )


def _no_metrics() -> ResourceMetricsIntelligence:
    return ResourceMetricsIntelligence(status=DataSourceStatus.UNAVAILABLE)


def _unsupported_metrics() -> ResourceMetricsIntelligence:
    return ResourceMetricsIntelligence(status=DataSourceStatus.UNSUPPORTED)


def _cost_intel(cost: Optional[Decimal] = None) -> ResourceCostIntelligence:
    from app.schemas.cost_correlation import CostAttributionLevel
    from app.schemas.resource_intelligence import ResourceCostIntelligence

    return ResourceCostIntelligence(
        status=DataSourceStatus.AVAILABLE,
        cost=cost,
        currency="USD" if cost is not None else None,
        attribution=(
            CostAttributionLevel.SERVICE_REGION_ALLOCATED
            if cost is not None
            else CostAttributionLevel.NONE
        ),
    )


def _intel_record(
    *,
    resource_id: str = "r-test",
    resource_type: str = ResourceType.EC2_INSTANCE.value,
    service: str = "ec2",
    status: str = "running",
    metadata: Optional[Dict[str, Any]] = None,
    metrics: Optional[ResourceMetricsIntelligence] = None,
    cost: Optional[Decimal] = None,
) -> ResourceIntelligenceRecord:
    from app.schemas.cost_correlation import CostAttributionLevel

    return ResourceIntelligenceRecord(
        account_id=_ACCOUNT_DB_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        resource_id=resource_id,
        resource_type=resource_type,
        service=service,
        region="us-east-1",
        status=status,
        metadata=metadata or {},
        cost=cost,
        currency="USD" if cost is not None else None,
        cost_attribution=CostAttributionLevel.NONE,
        cost_detail=_cost_intel(cost),
        metrics=metrics or _no_metrics(),
    )


# ---------------------------------------------------------------------------
# EC2 Stopped with EBS
# ---------------------------------------------------------------------------


class TestEc2StoppedWithEbsRule:
    rule = Ec2StoppedWithEbsRule()

    def test_stopped_instance_flagged(self):
        # Rule now requires attached_volume_count > 0 in metadata
        record = _intel_record(
            resource_type=ResourceType.EC2_INSTANCE.value,
            status="stopped",
            metadata={
                "instance_type": "t3.medium",
                "attached_volume_count": 1,
                "attached_volume_ids": ["vol-abc123"],
            },
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.rule_id == "ec2_stopped_with_ebs"
        assert finding.severity == FindingSeverity.MEDIUM

    def test_running_instance_not_flagged(self):
        record = _intel_record(
            resource_type=ResourceType.EC2_INSTANCE.value,
            status="running",
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_non_ec2_ignored(self):
        record = _intel_record(
            resource_type=ResourceType.EBS_VOLUME.value,
            service="ebs",
            status="stopped",
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None


# ---------------------------------------------------------------------------
# RDS Idle
# ---------------------------------------------------------------------------


class TestRdsIdleRule:
    rule = RdsIdleRule()

    def _rds_record(
        self,
        cpu_values: List[float],
        conn_values: List[float],
        status: str = "available",
    ) -> ResourceIntelligenceRecord:
        points = _metric_points("CPUUtilization", cpu_values) + _metric_points(
            "DatabaseConnections", conn_values, statistic="Average"
        )
        return _intel_record(
            resource_type=ResourceType.RDS_INSTANCE.value,
            service="rds",
            status=status,
            metrics=_metrics_with(points),
            cost=Decimal("50.00"),
        )

    def test_idle_rds_flagged(self):
        record = self._rds_record(
            [2.0, 1.5, 2.1, 1.8, 2.3, 1.9, 2.0, 1.7], [0.0, 0.0, 0.0, 0.1, 0.0, 0.0, 0.0, 0.0]
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.rule_id == "rds_idle"
        assert finding.severity == FindingSeverity.HIGH
        assert finding.confidence == FindingConfidence.HIGH

    def test_active_rds_not_flagged(self):
        record = self._rds_record(
            [40.0, 35.0, 45.0, 38.0, 42.0, 36.0, 44.0, 39.0],
            [10.0, 12.0, 8.0, 11.0, 9.0, 13.0, 10.0, 11.0],
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_low_cpu_but_active_connections_not_flagged(self):
        record = self._rds_record(
            [2.0, 1.5, 2.1, 1.8, 2.3, 1.9, 2.0, 1.7], [5.0, 6.0, 4.0, 7.0, 5.0, 6.0, 5.0, 5.0]
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_no_metrics_returns_info_finding(self):
        record = _intel_record(
            resource_type=ResourceType.RDS_INSTANCE.value,
            service="rds",
            status="available",
            metrics=_no_metrics(),
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.confidence == FindingConfidence.INSUFFICIENT_DATA

    def test_non_rds_ignored(self):
        record = _intel_record(resource_type=ResourceType.EC2_INSTANCE.value)
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None


# ---------------------------------------------------------------------------
# Aurora Idle
# ---------------------------------------------------------------------------


class TestAuroraIdleRule:
    rule = AuroraIdleRule()

    def _aurora_record(
        self,
        cpu_values: List[float],
        conn_values: List[float],
    ) -> ResourceIntelligenceRecord:
        points = _metric_points("CPUUtilization", cpu_values) + _metric_points(
            "DatabaseConnections", conn_values, statistic="Average"
        )
        return _intel_record(
            resource_type=ResourceType.RDS_CLUSTER.value,
            service="rds",
            status="available",
            metadata={"engine": "aurora-mysql"},
            metrics=_metrics_with(points),
            cost=Decimal("100.00"),
        )

    def test_idle_aurora_flagged(self):
        record = self._aurora_record(
            [2.0, 1.5, 2.1, 1.8, 2.3, 1.9, 2.0, 1.7], [0.0, 0.1, 0.0, 0.0, 0.0, 0.1, 0.0, 0.0]
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.rule_id == "aurora_idle"

    def test_active_aurora_not_flagged(self):
        record = self._aurora_record(
            [50.0, 45.0, 55.0, 48.0, 52.0, 46.0, 54.0, 49.0],
            [20.0, 25.0, 18.0, 22.0, 19.0, 24.0, 20.0, 21.0],
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_non_aurora_engine_ignored(self):
        points = _metric_points("CPUUtilization", [1.0] * 8)
        record = _intel_record(
            resource_type=ResourceType.RDS_CLUSTER.value,
            service="rds",
            metadata={"engine": "mysql"},  # Not Aurora
            metrics=_metrics_with(points),
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None


# ---------------------------------------------------------------------------
# Lambda Low Invocation
# ---------------------------------------------------------------------------


class TestLambdaLowInvocationRule:
    rule = LambdaLowInvocationRule()

    def _lambda_record(self, invocations: List[float]) -> ResourceIntelligenceRecord:
        points = _metric_points("Invocations", invocations, statistic="Sum")
        return _intel_record(
            resource_type=ResourceType.LAMBDA_FUNCTION.value,
            service="lambda",
            status="Active",
            metadata={"memory_mb": 256, "runtime": "python3.11"},
            metrics=_metrics_with(points),
        )

    def test_low_invocation_flagged(self):
        record = self._lambda_record([5.0, 3.0, 2.0, 4.0, 1.0, 3.0, 2.0, 5.0])  # ~25 total
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.rule_id == "lambda_low_invocation_rate"
        assert finding.severity == FindingSeverity.LOW

    def test_active_lambda_not_flagged(self):
        record = self._lambda_record([500.0, 480.0, 520.0, 490.0, 510.0, 495.0, 505.0, 488.0])
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_no_metrics_returns_none(self):
        record = _intel_record(
            resource_type=ResourceType.LAMBDA_FUNCTION.value,
            service="lambda",
            metrics=_no_metrics(),
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None


# ---------------------------------------------------------------------------
# Lambda Memory Rightsizing
# ---------------------------------------------------------------------------


class TestLambdaMemoryRightsizingRule:
    rule = LambdaMemoryRightsizingRule()

    def _lambda_record_with_duration(
        self,
        memory_mb: int,
        invocations: float,
        avg_duration: float,
    ) -> ResourceIntelligenceRecord:
        inv_points = _metric_points("Invocations", [invocations] * 8, statistic="Sum")
        dur_points = _metric_points("Duration", [avg_duration] * 8, statistic="Average")
        return _intel_record(
            resource_type=ResourceType.LAMBDA_FUNCTION.value,
            service="lambda",
            metadata={"memory_mb": memory_mb, "runtime": "nodejs18.x"},
            metrics=_metrics_with(inv_points + dur_points),
        )

    def test_high_memory_short_duration_flagged(self):
        record = self._lambda_record_with_duration(
            memory_mb=1024, invocations=100.0, avg_duration=50.0
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.rule_id == "lambda_memory_rightsizing"

    def test_low_memory_not_flagged(self):
        record = self._lambda_record_with_duration(
            memory_mb=128, invocations=100.0, avg_duration=50.0
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None  # < 512 MB threshold

    def test_long_duration_not_flagged(self):
        record = self._lambda_record_with_duration(
            memory_mb=1024, invocations=100.0, avg_duration=5000.0
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None


# ---------------------------------------------------------------------------
# DynamoDB Overprovisioned
# ---------------------------------------------------------------------------


class TestDynamoDBOverprovisionedRule:
    rule = DynamoDBOverprovisionedRule()

    def _dynamo_record(
        self,
        read_cap: int,
        write_cap: int,
        consumed_read: float,
        consumed_write: float,
        billing_mode: str = "PROVISIONED",
    ) -> ResourceIntelligenceRecord:
        read_pts = _metric_points("ConsumedReadCapacityUnits", [consumed_read] * 8, statistic="Sum")
        write_pts = _metric_points(
            "ConsumedWriteCapacityUnits", [consumed_write] * 8, statistic="Sum"
        )
        return _intel_record(
            resource_type=ResourceType.DYNAMODB_TABLE.value,
            service="dynamodb",
            status="active",
            metadata={
                "billing_mode": billing_mode,
                "read_capacity": read_cap,
                "write_capacity": write_cap,
            },
            metrics=_metrics_with(read_pts + write_pts),
            cost=Decimal("25.00"),
        )

    def test_overprovisioned_flagged(self):
        # Provisioned 100/100, consuming 5/5 (5% = below 25% threshold)
        record = self._dynamo_record(
            read_cap=100, write_cap=100, consumed_read=5.0, consumed_write=5.0
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.rule_id == "dynamodb_overprovisioned_capacity"

    def test_well_utilized_not_flagged(self):
        # Provisioned 100/100, consuming 80/70 (above 25% threshold)
        record = self._dynamo_record(
            read_cap=100, write_cap=100, consumed_read=80.0, consumed_write=70.0
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_on_demand_table_not_flagged(self):
        record = self._dynamo_record(
            read_cap=0,
            write_cap=0,
            consumed_read=5.0,
            consumed_write=5.0,
            billing_mode="PAY_PER_REQUEST",
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is None

    def test_no_metrics_returns_info(self):
        record = _intel_record(
            resource_type=ResourceType.DYNAMODB_TABLE.value,
            service="dynamodb",
            status="active",
            metadata={"billing_mode": "PROVISIONED", "read_capacity": 100, "write_capacity": 100},
            metrics=_no_metrics(),
        )
        finding = self.rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.confidence == FindingConfidence.INSUFFICIENT_DATA


# ---------------------------------------------------------------------------
# EIP Unassociated
# ---------------------------------------------------------------------------


class TestEIPUnassociatedRule:
    rule = EIPUnassociatedRule()

    def _eval(self, status: str, metadata: dict) -> Any:
        return self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="eipalloc-abc123",
            region="us-east-1",
            status=status,
            metadata=metadata,
        )

    def test_unassociated_eip_flagged(self):
        finding = self._eval("unassociated", {"public_ip": "1.2.3.4"})
        assert finding is not None
        assert finding.rule_id == "elastic_ip_unassociated"
        assert finding.severity == FindingSeverity.HIGH
        assert finding.remediation_supported is True
        assert finding.estimated_monthly_savings is not None

    def test_associated_eip_not_flagged(self):
        finding = self._eval("associated", {"public_ip": "1.2.3.4", "instance_id": "i-abc123"})
        assert finding is None

    def test_eip_with_association_id_not_flagged(self):
        finding = self._eval("unassociated", {"instance_id": "i-abc123"})
        assert finding is None


# ---------------------------------------------------------------------------
# NAT Gateway Low Utilization
# ---------------------------------------------------------------------------


class TestNatLowUtilizationRule:
    rule = NatLowUtilizationRule()

    def test_active_nat_returns_review_finding(self):
        # NAT rule now requires estimated_monthly_cost_usd in metadata
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="nat-abc123",
            region="us-east-1",
            status="available",
            metadata={
                "vpc_id": "vpc-123",
                "connectivity_type": "public",
                "estimated_monthly_cost_usd": 32.4,
            },
        )
        assert finding is not None
        assert finding.rule_id == "nat_gateway_low_utilization"
        assert finding.confidence == FindingConfidence.LOW

    def test_non_available_nat_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="nat-abc123",
            region="us-east-1",
            status="deleted",
            metadata={"estimated_monthly_cost_usd": 32.4},
        )
        assert finding is None


# ---------------------------------------------------------------------------
# ELB Low Utilization
# ---------------------------------------------------------------------------


class TestELBLowUtilizationRule:
    rule = ELBLowUtilizationRule()

    def test_active_lb_returns_review_finding(self):
        # ELB rule now requires estimated_monthly_cost_usd in metadata
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="arn:aws:elasticloadbalancing:us-east-1:123:loadbalancer/app/my-lb/abc",
            region="us-east-1",
            status="active",
            metadata={
                "type": "application",
                "scheme": "internet-facing",
                "estimated_monthly_cost_usd": 5.76,
            },
        )
        assert finding is not None
        assert finding.rule_id == "elb_low_utilization"
        assert finding.confidence == FindingConfidence.LOW

    def test_inactive_lb_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="arn:aws:elasticloadbalancing:us-east-1:123:loadbalancer/app/my-lb/abc",
            region="us-east-1",
            status="provisioning",
            metadata={"estimated_monthly_cost_usd": 5.76},
        )
        assert finding is None


# ---------------------------------------------------------------------------
# ECR Old Images
# ---------------------------------------------------------------------------


class TestECROldImagesRule:
    rule = ECROldImagesRule()

    def _old_date(self, days_ago: int) -> str:
        dt = datetime.now(tz=timezone.utc) - timedelta(days=days_ago)
        return dt.isoformat()

    def test_old_untagged_images_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="my-service-repo",
            region="us-east-1",
            status="active",
            metadata={
                "image_count": 50,
                "untagged_image_count": 10,
                "oldest_image_pushed_at": self._old_date(200),
            },
        )
        assert finding is not None
        assert finding.rule_id == "ecr_old_untagged_images"

    def test_few_untagged_images_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="my-service-repo",
            region="us-east-1",
            status="active",
            metadata={
                "image_count": 20,
                "untagged_image_count": 2,
                "oldest_image_pushed_at": self._old_date(200),
            },
        )
        assert finding is None  # < 5 untagged threshold

    def test_recent_images_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="my-service-repo",
            region="us-east-1",
            status="active",
            metadata={
                "image_count": 50,
                "untagged_image_count": 10,
                "oldest_image_pushed_at": self._old_date(30),  # Recent
            },
        )
        assert finding is None  # Under 90-day threshold

    def test_empty_repo_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="empty-repo",
            region="us-east-1",
            status="active",
            metadata={"image_count": 0, "untagged_image_count": 0},
        )
        assert finding is None


# ---------------------------------------------------------------------------
# CloudWatch Log Retention
# ---------------------------------------------------------------------------


class TestCloudWatchLogRetentionNotSetRule:
    rule = CloudWatchLogRetentionNotSetRule()

    def _eval(self, retention_days: Optional[int], stored_bytes: int) -> Any:
        return self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="/aws/lambda/my-function",
            region="us-east-1",
            status="active",
            metadata={
                "retention_in_days": retention_days,
                "stored_bytes": stored_bytes,
                "stored_gb": stored_bytes / (1024**3),
            },
        )

    def test_no_retention_large_group_flagged(self):
        finding = self._eval(None, 500 * 1024 * 1024)  # 500 MB
        assert finding is not None
        assert finding.rule_id == "cloudwatch_log_retention_not_set"
        assert finding.remediation_supported is True

    def test_has_retention_not_flagged(self):
        finding = self._eval(90, 500 * 1024 * 1024)
        assert finding is None

    def test_tiny_group_not_flagged(self):
        finding = self._eval(None, 1024)  # 1 KB — below min threshold
        assert finding is None


class TestCloudWatchLogRetentionExcessiveRule:
    rule = CloudWatchLogRetentionExcessiveRule()

    def test_excessive_retention_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="/aws/lambda/my-function",
            region="us-east-1",
            status="active",
            metadata={
                "retention_in_days": 3650,
                "stored_bytes": 500 * 1024 * 1024,
                "stored_gb": 0.5,
            },
        )
        assert finding is not None
        assert finding.rule_id == "cloudwatch_log_retention_excessive"

    def test_normal_retention_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="/aws/lambda/my-function",
            region="us-east-1",
            status="active",
            metadata={"retention_in_days": 90, "stored_bytes": 500 * 1024 * 1024},
        )
        assert finding is None

    def test_no_retention_policy_not_flagged_by_this_rule(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="/aws/lambda/my-function",
            region="us-east-1",
            status="active",
            metadata={"retention_in_days": None, "stored_bytes": 500 * 1024 * 1024},
        )
        assert finding is None  # Handled by the other rule


# ---------------------------------------------------------------------------
# OpenSearch Low Utilization
# ---------------------------------------------------------------------------


class TestOpenSearchLowUtilizationRule:
    rule = OpenSearchLowUtilizationRule()

    def test_multi_node_domain_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="my-search-domain",
            region="us-east-1",
            status="active",
            metadata={
                "instance_type": "r6g.xlarge.search",
                "instance_count": 3,
                "dedicated_master_enabled": True,
                "master_instance_count": 3,
                "engine_version": "OpenSearch_2.9",
            },
        )
        assert finding is not None
        assert finding.rule_id == "opensearch_low_utilization"
        assert finding.confidence == FindingConfidence.LOW

    def test_single_node_no_master_not_flagged(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="dev-search-domain",
            region="us-east-1",
            status="active",
            metadata={
                "instance_type": "t3.small.search",
                "instance_count": 1,
                "dedicated_master_enabled": False,
            },
        )
        assert finding is None


# ---------------------------------------------------------------------------
# EBS Old Snapshot
# ---------------------------------------------------------------------------


class TestEBSOldSnapshotRule:
    rule = EBSOldSnapshotRule()

    def test_old_snapshot_flagged(self):
        old_date = datetime.now(tz=timezone.utc) - timedelta(days=200)
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="snap-abc123",
            region="us-east-1",
            status="completed",
            metadata={"volume_size_gb": 100, "volume_id": "vol-abc"},
            created_at=old_date,
        )
        assert finding is not None
        assert finding.rule_id == "ebs_old_snapshot"
        assert finding.estimated_monthly_savings is not None  # 100 GB * $0.05

    def test_recent_snapshot_not_flagged(self):
        recent_date = datetime.now(tz=timezone.utc) - timedelta(days=30)
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="snap-abc123",
            region="us-east-1",
            status="completed",
            metadata={"volume_size_gb": 100},
            created_at=recent_date,
        )
        assert finding is None

    def test_no_created_at_returns_none(self):
        finding = self.rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="snap-abc123",
            region="us-east-1",
            status="completed",
            metadata={},
            created_at=None,
        )
        assert finding is None


# ---------------------------------------------------------------------------
# IAM Permission Registry
# ---------------------------------------------------------------------------


class TestIAMPermissionRegistry:
    def test_known_rule_has_metadata(self):
        meta = get_rule_iam_metadata("ec2_idle_underutilized")
        assert meta is not None
        assert meta.rule_id == "ec2_idle_underutilized"
        assert meta.service == "ec2"
        assert meta.remediation_supported is True
        assert "ec2:StopInstances" in meta.required_mutation_permissions

    def test_eip_rule_has_executor(self):
        meta = get_rule_iam_metadata("elastic_ip_unassociated")
        assert meta is not None
        assert meta.remediation_supported is True
        assert "ec2:ReleaseAddress" in meta.required_mutation_permissions

    def test_cw_logs_retention_has_executor(self):
        meta = get_rule_iam_metadata("cloudwatch_log_retention_not_set")
        assert meta is not None
        assert meta.remediation_supported is True
        assert "logs:PutRetentionPolicy" in meta.required_mutation_permissions

    def test_rds_idle_no_executor(self):
        meta = get_rule_iam_metadata("rds_idle")
        assert meta is not None
        assert meta.remediation_supported is False

    def test_unknown_rule_returns_none(self):
        meta = get_rule_iam_metadata("nonexistent_rule_xyz")
        assert meta is None

    def test_all_rules_have_valid_structure(self):
        rules = get_all_rules()
        assert len(rules) >= 15  # We have at least 15 rules
        for rule in rules:
            assert rule.rule_id
            assert rule.service
            assert isinstance(rule.remediation_supported, bool)

    def test_is_remediation_supported(self):
        assert is_remediation_supported("ec2_idle_underutilized") is True
        assert is_remediation_supported("rds_idle") is False
        assert is_remediation_supported("unknown_rule") is False

    def test_get_required_permissions(self):
        perms = get_required_permissions("ebs_unattached")
        assert "ec2:CreateSnapshot" in perms
        assert "ec2:DeleteVolume" in perms


# ---------------------------------------------------------------------------
# Finding remediation_supported is auto-populated
# ---------------------------------------------------------------------------


class TestFindingRemediationMetadata:
    """Verify build_finding/build_inventory_finding populate IAM metadata."""

    def test_ec2_idle_finding_has_remediation(self):
        from app.services.optimization.rules.ec2_idle import Ec2IdleRule

        rule = Ec2IdleRule()
        points = _metric_points("CPUUtilization", [2.0] * 8)
        record = _intel_record(
            resource_type=ResourceType.EC2_INSTANCE.value,
            status="running",
            metrics=_metrics_with(points),
        )
        finding = rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.remediation_supported is True
        assert "ec2:StopInstances" in finding.required_permissions

    def test_eip_finding_has_remediation(self):
        rule = EIPUnassociatedRule()
        finding = rule.evaluate_inventory(
            account_id=_ACCOUNT_DB_ID,
            aws_account_id=_AWS_ACCOUNT_ID,
            resource_id="eipalloc-test",
            region="us-east-1",
            status="unassociated",
            metadata={"public_ip": "1.2.3.4"},
        )
        assert finding is not None
        assert finding.remediation_supported is True
        assert "ec2:ReleaseAddress" in finding.required_permissions

    def test_rds_finding_no_remediation(self):
        rule = RdsIdleRule()
        points = _metric_points("CPUUtilization", [2.0] * 8) + _metric_points(
            "DatabaseConnections", [0.0] * 8, statistic="Average"
        )
        record = _intel_record(
            resource_type=ResourceType.RDS_INSTANCE.value,
            service="rds",
            status="available",
            metrics=_metrics_with(points),
        )
        finding = rule.evaluate(record, cost_start_date=_COST_START, cost_end_date=_COST_END)
        assert finding is not None
        assert finding.remediation_supported is False
        # required_permissions may list the IAM actions that WOULD be needed
        # (informational metadata for users to review IAM requirements)
        # They are non-empty even when remediation_supported=False
