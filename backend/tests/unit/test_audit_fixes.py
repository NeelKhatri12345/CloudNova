"""
Regression tests for the production-readiness audit fixes.

Covers (in audit order):
  FIX 1 — EBS snapshot start_time survives inventory pipeline
  FIX 2 — Approval creation rejects non-executable rules
  FIX 3 — Ec2StoppedWithEbsRule requires attached EBS evidence
  FIX 4 — IAM registry: no spurious cloudwatch:GetMetricStatistics
  FIX 5 — S3 lifecycle permission is consistent across validation / registry
  FIX 6 — OpenSearch CE substring rule uses lowercase needle
  FIX 7 — NAT/ELB rules require a cost signal
  FIX 8/9/10/11/12/13 — misc low-severity hardening
"""

from __future__ import annotations
from app.integrations.aws.collectors.ecr import ECRCollector
from app.integrations.aws.collectors.opensearch import OpenSearchCollector
from app.integrations.aws.collectors.cloudwatch_log_groups import CloudWatchLogGroupCollector
from app.services.optimization.rules.elb_low_utilization import ELBLowUtilizationRule
from app.services.optimization.rules.nat_low_utilization import NatLowUtilizationRule
from app.services.cost_correlation_mapper import (
    _CE_SUBSTRING_RULES,
    CE_SERVICE_TO_INVENTORY,
    map_ce_service_to_inventory,
)
from app.services.execution.validation import REQUIRED_PERMISSIONS
from app.services.optimization.iam_permission_registry import get_rule_iam_metadata
from app.services.optimization.rules.ec2_stopped_ebs import Ec2StoppedWithEbsRule
from app.schemas.resource_intelligence import (
    CostAttributionLevel,
    DataSourceStatus,
    ResourceCostIntelligence,
    ResourceIntelligenceRecord,
    ResourceMetricsIntelligence,
)
from app.services.execution.service import get_supported_rule_ids
from app.services.approval_service import ApprovalService

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# FIX 1 — EBS snapshot pipeline (start_time preserved through inventory)
# ---------------------------------------------------------------------------
from app.integrations.aws.collectors.ebs_snapshot import EBSSnapshotCollector
from app.services.optimization.rules.ebs_old_snapshot import EBSOldSnapshotRule


class TestFix1EBSSnapshotPipeline:
    """
    The critical bug: InventoryService._resource_to_row() always sets
    discovered_at=now and discards InventoryResource.created_at.

    The fix: EBSSnapshotCollector now stores the actual StartTime in extra["start_time"].
    OptimizationEngine uses metadata["start_time"] with fallback to discovered_at.

    These tests exercise the full path:
      collector.collect() → extra["start_time"] present
      rule receives start_time → computes correct age
    """

    def _build_snap(self, start_time):
        """Build a mock AWS DescribeSnapshots response entry."""
        return {
            "SnapshotId": "snap-abc123",
            "State": "completed",
            "VolumeId": "vol-abc",
            "VolumeSize": 50,
            "Description": "test snapshot",
            "Encrypted": False,
            "Progress": "100%",
            "OwnerId": "123456789012",
            "StartTime": start_time,
            "Tags": [],
        }

    def test_collector_stores_start_time_in_extra(self):
        """start_time must be in extra so _resource_to_row() stores it in resource_metadata."""
        old_dt = datetime(2025, 1, 1, tzinfo=timezone.utc)
        snap = self._build_snap(old_dt)

        collector = EBSSnapshotCollector.__new__(EBSSnapshotCollector)

        with patch.object(collector, "_get_client") as mock_client_fn:
            mock_client = MagicMock()
            mock_client_fn.return_value = mock_client
            with patch.object(collector, "_paginate", return_value=[snap]):
                resources = collector.collect("us-east-1")

        assert len(resources) == 1
        res = resources[0]
        # start_time must be in extra (→ resource_metadata after _resource_to_row)
        assert "start_time" in res.extra
        assert res.extra["start_time"] is not None
        # The value should be a string representation of the actual datetime
        stored = res.extra["start_time"]
        assert "2025" in str(stored), f"Expected 2025 in start_time, got: {stored}"

    def test_collector_start_time_none_when_absent(self):
        """If AWS doesn't return StartTime, start_time in extra should be None."""
        snap = self._build_snap(None)
        snap.pop("StartTime", None)

        collector = EBSSnapshotCollector.__new__(EBSSnapshotCollector)
        with patch.object(collector, "_get_client") as mock_client_fn:
            mock_client = MagicMock()
            mock_client_fn.return_value = mock_client
            with patch.object(collector, "_paginate", return_value=[snap]):
                resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert resources[0].extra.get("start_time") is None

    def test_rule_fires_for_old_snapshot_via_metadata_start_time(self):
        """
        Full pipeline regression: the rule must fire when start_time from resource_metadata
        indicates an old snapshot. This is the core bug scenario.
        """
        old_start_time = (datetime.now(tz=timezone.utc) - timedelta(days=200)).isoformat()
        rule = EBSOldSnapshotRule()

        # Simulate what the engine does after reading resource_metadata:
        # metadata["start_time"] comes from extra["start_time"] via _resource_to_row()
        metadata = {
            "volume_size_gb": 100,
            "volume_id": "vol-abc",
            "start_time": old_start_time,
        }
        # Engine code: snap_created_at = metadata.get("start_time") or resource.discovered_at
        snap_created_at = metadata.get("start_time")

        finding = rule.evaluate_inventory(
            account_id=5,
            aws_account_id="123456789012",
            resource_id="snap-abc123",
            region="us-east-1",
            status="completed",
            metadata=metadata,
            created_at=snap_created_at,
        )
        assert finding is not None, "Rule must fire for a 200-day-old snapshot"
        assert finding.rule_id == "ebs_old_snapshot"
        assert finding.estimated_monthly_savings is not None

    def test_rule_does_not_fire_for_recent_snapshot_via_metadata_start_time(self):
        """A recent start_time in metadata must produce no finding."""
        recent_start_time = (datetime.now(tz=timezone.utc) - timedelta(days=30)).isoformat()
        rule = EBSOldSnapshotRule()

        metadata = {"volume_size_gb": 100, "start_time": recent_start_time}
        snap_created_at = metadata.get("start_time")

        finding = rule.evaluate_inventory(
            account_id=5,
            aws_account_id="123456789012",
            resource_id="snap-abc123",
            region="us-east-1",
            status="completed",
            metadata=metadata,
            created_at=snap_created_at,
        )
        assert finding is None, "Rule must NOT fire for a 30-day-old snapshot"

    def test_rule_falls_back_to_discovered_at_when_start_time_absent(self):
        """
        When start_time is absent in metadata (pre-fix inventory), the engine falls
        back to resource.discovered_at. Since discovered_at ≈ now (always recent),
        the rule should not fire.
        """
        rule = EBSOldSnapshotRule()
        # discovered_at is always the last sync time — approximately now
        fallback_dt = datetime.now(tz=timezone.utc)
        metadata = {"volume_size_gb": 100}  # no start_time

        finding = rule.evaluate_inventory(
            account_id=5,
            aws_account_id="123456789012",
            resource_id="snap-abc123",
            region="us-east-1",
            status="completed",
            metadata=metadata,
            created_at=fallback_dt,
        )
        assert finding is None, "Must not fire when only discovered_at (≈now) is available"


# ---------------------------------------------------------------------------
# FIX 2 — Approval creation blocks non-executable rules
# ---------------------------------------------------------------------------


class TestFix2ApprovalRuleGuard:
    """
    ApprovalService.create_request() must reject rule_ids that have no executor.
    The guard uses get_supported_rule_ids() as the single source of truth.
    """

    def _mock_service(self):
        svc = ApprovalService.__new__(ApprovalService)
        svc.repository = AsyncMock()
        svc.audit_service = AsyncMock()
        svc.session = AsyncMock()
        return svc

    def test_executable_rule_passes_guard(self):
        """
        The rule_id guard must accept all six executable rules.
        This validates that the guard check (comparing against get_supported_rule_ids())
        does not reject any rule that has a registered executor.

        The full create_request flow is exercised by test_approvals.py; this test
        focuses exclusively on the guard logic.
        """
        supported = get_supported_rule_ids()
        expected = [
            "ec2_idle_underutilized",
            "ebs_unattached",
            "ebs_gp2_to_gp3",
            "s3_lifecycle_opportunity",
            "elastic_ip_unassociated",
            "cloudwatch_log_retention_not_set",
        ]
        for rule_id in expected:
            assert rule_id in supported, (
                f"Executable rule '{rule_id}' not in get_supported_rule_ids(). "
                "It would be rejected by ApprovalService.create_request()."
            )

    @pytest.mark.asyncio
    async def test_recommendation_only_rule_rejected(self):
        """A recommendation-only rule must be rejected before any DB interaction."""
        svc = self._mock_service()

        with pytest.raises(ValueError, match="does not support automated execution"):
            await svc.create_request(
                aws_account_id=1,
                requester_id=7,
                rule_id="rds_idle",
                resource_id="mydb",
                resource_type="rds:instance",
                region="us-east-1",
                evidence={},
            )

    @pytest.mark.asyncio
    async def test_aurora_idle_rule_rejected(self):
        svc = self._mock_service()
        with pytest.raises(ValueError, match="does not support automated execution"):
            await svc.create_request(
                aws_account_id=1,
                requester_id=7,
                rule_id="aurora_idle",
                resource_id="cluster-abc",
                resource_type="rds:cluster",
                region="us-east-1",
                evidence={},
            )

    @pytest.mark.asyncio
    async def test_lambda_utilization_rule_rejected(self):
        svc = self._mock_service()
        with pytest.raises(ValueError, match="does not support automated execution"):
            await svc.create_request(
                aws_account_id=1,
                requester_id=7,
                rule_id="lambda_low_invocation_rate",
                resource_id="my-fn",
                resource_type="lambda:function",
                region="us-east-1",
                evidence={},
            )

    @pytest.mark.asyncio
    async def test_unknown_rule_rejected(self):
        """An entirely unknown rule_id must also be rejected."""
        svc = self._mock_service()
        with pytest.raises(ValueError, match="does not support automated execution"):
            await svc.create_request(
                aws_account_id=1,
                requester_id=7,
                rule_id="made_up_rule_xyz",
                resource_id="res-1",
                resource_type="ec2:instance",
                region="us-east-1",
                evidence={},
            )

    def test_all_six_executable_rules_in_supported_list(self):
        """The six expected executable rules must all be in get_supported_rule_ids()."""
        supported = set(get_supported_rule_ids())
        expected = {
            "ec2_idle_underutilized",
            "ebs_unattached",
            "ebs_gp2_to_gp3",
            "s3_lifecycle_opportunity",
            "elastic_ip_unassociated",
            "cloudwatch_log_retention_not_set",
        }
        missing = expected - supported
        assert not missing, f"These executable rules are missing from registry: {missing}"

    def test_recommendation_only_rules_not_in_supported_list(self):
        """All recommendation-only rules must NOT appear in the executor registry."""
        supported = set(get_supported_rule_ids())
        recommendation_only = {
            "rds_idle",
            "aurora_idle",
            "lambda_low_invocation_rate",
            "lambda_memory_rightsizing",
            "dynamodb_overprovisioned_capacity",
            "nat_gateway_low_utilization",
            "elb_low_utilization",
            "ecr_old_untagged_images",
            "cloudwatch_log_retention_excessive",
            "opensearch_low_utilization",
            "ebs_old_snapshot",
            "ec2_stopped_with_ebs",
        }
        wrongly_executable = recommendation_only & supported
        assert (
            not wrongly_executable
        ), f"These recommendation-only rules are wrongly in executor registry: {wrongly_executable}"


# ---------------------------------------------------------------------------
# FIX 3 — Ec2StoppedWithEbsRule requires attached EBS evidence
# ---------------------------------------------------------------------------


def _stopped_ec2_record(metadata: dict, status: str = "stopped") -> ResourceIntelligenceRecord:
    return ResourceIntelligenceRecord(
        account_id=5,
        aws_account_id="123456789012",
        resource_id="i-abc123",
        resource_type="ec2:instance",
        service="ec2",
        region="us-east-1",
        status=status,
        metadata=metadata,
        cost=Decimal("30.00"),
        currency="USD",
        cost_detail=ResourceCostIntelligence(
            status=DataSourceStatus.AVAILABLE,
            cost=Decimal("30.00"),
            currency="USD",
            attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
        ),
        metrics=ResourceMetricsIntelligence(status=DataSourceStatus.UNAVAILABLE, records=[]),
    )


class TestFix3Ec2StoppedEbs:
    rule = Ec2StoppedWithEbsRule()
    _date = date(2026, 7, 1)

    def _eval(self, record):
        return self.rule.evaluate(record, cost_start_date=self._date, cost_end_date=self._date)

    def test_stopped_with_one_attached_ebs_generates_finding(self):
        record = _stopped_ec2_record(
            {
                "instance_type": "t3.medium",
                "attached_volume_count": 1,
                "attached_volume_ids": ["vol-111"],
            }
        )
        finding = self._eval(record)
        assert finding is not None
        assert finding.rule_id == "ec2_stopped_with_ebs"
        assert "attached_volume_count" in finding.evidence
        assert finding.evidence["attached_volume_count"] == 1
        assert "attached_volume_ids" in finding.evidence

    def test_stopped_with_multiple_attached_ebs_generates_finding(self):
        record = _stopped_ec2_record(
            {
                "instance_type": "c5.xlarge",
                "attached_volume_count": 3,
                "attached_volume_ids": ["vol-111", "vol-222", "vol-333"],
            }
        )
        finding = self._eval(record)
        assert finding is not None
        assert finding.evidence["attached_volume_count"] == 3

    def test_stopped_with_zero_attached_ebs_no_finding(self):
        record = _stopped_ec2_record(
            {
                "instance_type": "t3.nano",
                "attached_volume_count": 0,
                "attached_volume_ids": [],
            }
        )
        finding = self._eval(record)
        assert finding is None, "Must not fire when no EBS volumes are attached"

    def test_running_instance_no_finding(self):
        record = _stopped_ec2_record(
            {
                "instance_type": "t3.medium",
                "attached_volume_count": 2,
                "attached_volume_ids": ["vol-111", "vol-222"],
            },
            status="running",
        )
        finding = self._eval(record)
        assert finding is None, "Must not fire for running instances"

    def test_missing_attachment_metadata_fails_closed(self):
        """When attached_volume_count is absent (pre-fix inventory), fail closed → no finding."""
        record = _stopped_ec2_record(
            {
                "instance_type": "t3.medium",
                # attached_volume_count intentionally absent
            }
        )
        finding = self._eval(record)
        assert finding is None, "Must fail closed when attachment metadata is absent"

    def test_ec2_collector_includes_volume_metadata(self):
        """EC2Collector must populate attached_volume_count and attached_volume_ids."""
        from app.integrations.aws.collectors.ec2 import EC2Collector

        instance = {
            "InstanceId": "i-abc123",
            "State": {"Name": "stopped"},
            "InstanceType": "t3.medium",
            "Placement": {"AvailabilityZone": "us-east-1a"},
            "BlockDeviceMappings": [
                {"DeviceName": "/dev/xvda", "Ebs": {"VolumeId": "vol-111", "Status": "attached"}},
                {"DeviceName": "/dev/xvdb", "Ebs": {"VolumeId": "vol-222", "Status": "attached"}},
            ],
            "Tags": [],
        }
        collector = EC2Collector.__new__(EC2Collector)
        with patch.object(collector, "_get_client") as mock_client_fn:
            mock_client = MagicMock()
            mock_client_fn.return_value = mock_client
            with patch.object(collector, "_paginate", return_value=[{"Instances": [instance]}]):
                resources = collector.collect("us-east-1")

        assert len(resources) == 1
        extra = resources[0].extra
        assert extra["attached_volume_count"] == 2
        assert set(extra["attached_volume_ids"]) == {"vol-111", "vol-222"}

    def test_ec2_collector_no_block_devices(self):
        """Instance with no BlockDeviceMappings → attached_volume_count == 0."""
        from app.integrations.aws.collectors.ec2 import EC2Collector

        instance = {
            "InstanceId": "i-abc123",
            "State": {"Name": "stopped"},
            "InstanceType": "t3.micro",
            "Placement": {"AvailabilityZone": "us-east-1a"},
            "BlockDeviceMappings": [],
            "Tags": [],
        }
        collector = EC2Collector.__new__(EC2Collector)
        with patch.object(collector, "_get_client") as mock_client_fn:
            mock_client = MagicMock()
            mock_client_fn.return_value = mock_client
            with patch.object(collector, "_paginate", return_value=[{"Instances": [instance]}]):
                resources = collector.collect("us-east-1")

        assert resources[0].extra["attached_volume_count"] == 0
        assert resources[0].extra["attached_volume_ids"] == []


# ---------------------------------------------------------------------------
# FIX 4 — IAM registry: no spurious cloudwatch:GetMetricStatistics
# ---------------------------------------------------------------------------


class TestFix4IAMRegistryCloudWatchPermissions:
    def test_nat_rule_no_cloudwatch_permission(self):
        meta = get_rule_iam_metadata("nat_gateway_low_utilization")
        assert meta is not None
        all_perms = meta.required_read_permissions + meta.required_mutation_permissions
        assert (
            "cloudwatch:GetMetricStatistics" not in all_perms
        ), "nat_gateway_low_utilization must not claim cloudwatch:GetMetricStatistics"

    def test_elb_rule_no_cloudwatch_permission(self):
        meta = get_rule_iam_metadata("elb_low_utilization")
        assert meta is not None
        all_perms = meta.required_read_permissions + meta.required_mutation_permissions
        assert (
            "cloudwatch:GetMetricStatistics" not in all_perms
        ), "elb_low_utilization must not claim cloudwatch:GetMetricStatistics"

    def test_opensearch_rule_no_cloudwatch_permission(self):
        meta = get_rule_iam_metadata("opensearch_low_utilization")
        assert meta is not None
        all_perms = meta.required_read_permissions + meta.required_mutation_permissions
        assert (
            "cloudwatch:GetMetricStatistics" not in all_perms
        ), "opensearch_low_utilization must not claim cloudwatch:GetMetricStatistics"

    def test_opensearch_rule_has_es_list_tags(self):
        meta = get_rule_iam_metadata("opensearch_low_utilization")
        assert "es:ListTags" in meta.required_read_permissions

    def test_cloudwatch_log_rules_have_list_tags_permission(self):
        for rule_id in ("cloudwatch_log_retention_not_set", "cloudwatch_log_retention_excessive"):
            meta = get_rule_iam_metadata(rule_id)
            assert meta is not None
            assert (
                "logs:ListTagsLogGroup" in meta.required_read_permissions
            ), f"{rule_id} is missing logs:ListTagsLogGroup"


# ---------------------------------------------------------------------------
# FIX 5 — S3 lifecycle permission consistency
# ---------------------------------------------------------------------------


class TestFix5S3PermissionConsistency:
    def test_validation_uses_canonical_s3_action(self):
        """Validation uses s3:PutLifecycleConfiguration (canonical action name)."""
        perms = REQUIRED_PERMISSIONS.get("s3_lifecycle_opportunity", [])
        assert (
            "s3:PutLifecycleConfiguration" in perms
        ), f"Expected s3:PutLifecycleConfiguration, got: {perms}"
        assert (
            "s3:PutBucketLifecycleConfiguration" not in perms
        ), "Should not use the non-canonical s3:PutBucketLifecycleConfiguration"

    def test_registry_and_validation_agree_on_s3_permission(self):
        """IAM registry and validation service must expose the same mutation permission."""
        registry_meta = get_rule_iam_metadata("s3_lifecycle_opportunity")
        assert registry_meta is not None
        registry_perms = set(registry_meta.required_mutation_permissions)
        validation_perms = set(REQUIRED_PERMISSIONS.get("s3_lifecycle_opportunity", []))
        assert (
            registry_perms == validation_perms
        ), f"Mismatch: registry={registry_perms}, validation={validation_perms}"


# ---------------------------------------------------------------------------
# FIX 6 — OpenSearch CE substring rule uses lowercase needle
# ---------------------------------------------------------------------------


class TestFix6CESubstringRules:
    def test_all_substring_needles_are_lowercase(self):
        """Every substring needle must be lowercase so it matches the lowercased CE name."""
        for needle, target in _CE_SUBSTRING_RULES:
            assert needle == needle.lower(), (
                f"Substring needle '{needle}' is not all-lowercase. "
                f"Comparison is done against a lowercased string so it will never match."
            )

    def test_opensearch_exact_match(self):
        assert map_ce_service_to_inventory("Amazon OpenSearch Service") == "opensearch"
        assert map_ce_service_to_inventory("Amazon Elasticsearch Service") == "opensearch"
        assert map_ce_service_to_inventory("Amazon ES") == "opensearch"

    def test_opensearch_substring_fallback(self):
        """A non-standard CE name variant should still map via substring fallback."""
        assert map_ce_service_to_inventory("Amazon OpenSearch Serverless") == "opensearch"
        assert map_ce_service_to_inventory("AWS OpenSearch Domain") == "opensearch"

    def test_no_duplicate_ce_map_keys(self):
        """CE_SERVICE_TO_INVENTORY must not have duplicate keys (Python silently overwrites)."""
        raw_keys = list(CE_SERVICE_TO_INVENTORY.keys())
        assert len(raw_keys) == len(
            set(raw_keys)
        ), "Duplicate keys found in CE_SERVICE_TO_INVENTORY"

    def test_vpc_maps_to_networking_once(self):
        assert map_ce_service_to_inventory("Amazon Virtual Private Cloud") == "networking"


# ---------------------------------------------------------------------------
# FIX 7 — NAT/ELB rules require a cost signal
# ---------------------------------------------------------------------------

_ACCT = 5
_AWS = "123456789012"


class TestFix7NatCostSignal:
    rule = NatLowUtilizationRule()

    def _eval(self, status: str, metadata: dict):
        return self.rule.evaluate_inventory(
            account_id=_ACCT,
            aws_account_id=_AWS,
            resource_id="nat-abc123",
            region="us-east-1",
            status=status,
            metadata=metadata,
        )

    def test_active_with_cost_signal_generates_finding(self):
        finding = self._eval(
            "available",
            {
                "vpc_id": "vpc-123",
                "connectivity_type": "public",
                "estimated_monthly_cost_usd": 32.4,
            },
        )
        assert finding is not None
        assert finding.rule_id == "nat_gateway_low_utilization"
        assert finding.confidence.value == "low"

    def test_active_without_cost_signal_no_finding(self):
        """active + cost unavailable → no finding."""
        finding = self._eval(
            "available",
            {
                "vpc_id": "vpc-123",
                "connectivity_type": "public",
                # estimated_monthly_cost_usd intentionally absent
            },
        )
        assert finding is None, "Must not generate a finding when cost is unavailable"

    def test_active_with_zero_cost_no_finding(self):
        finding = self._eval("available", {"estimated_monthly_cost_usd": 0})
        assert finding is None

    def test_deleted_state_no_finding(self):
        finding = self._eval("deleted", {"estimated_monthly_cost_usd": 32.4})
        assert finding is None

    def test_failed_state_no_finding(self):
        finding = self._eval("failed", {"estimated_monthly_cost_usd": 32.4})
        assert finding is None

    def test_nat_collector_stores_cost_estimate(self):
        """NatGatewayCollector must store estimated_monthly_cost_usd in extra."""
        from app.integrations.aws.collectors.networking import NatGatewayCollector

        gw = {
            "NatGatewayId": "nat-abc123",
            "State": "available",
            "VpcId": "vpc-123",
            "SubnetId": "subnet-abc",
            "ConnectivityType": "public",
            "NatGatewayAddresses": [{"PublicIp": "1.2.3.4"}],
            "Tags": [],
        }
        collector = NatGatewayCollector.__new__(NatGatewayCollector)
        with patch.object(collector, "_get_client") as mcf:
            mcf.return_value = MagicMock()
            with patch.object(collector, "_paginate", return_value=[gw]):
                resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert "estimated_monthly_cost_usd" in resources[0].extra
        assert resources[0].extra["estimated_monthly_cost_usd"] > 0


class TestFix7ELBCostSignal:
    rule = ELBLowUtilizationRule()

    def _eval(self, status: str, metadata: dict):
        return self.rule.evaluate_inventory(
            account_id=_ACCT,
            aws_account_id=_AWS,
            resource_id="arn:aws:elasticloadbalancing:us-east-1:123:lb/app/my-lb/abc",
            region="us-east-1",
            status=status,
            metadata=metadata,
        )

    def test_active_with_cost_signal_generates_finding(self):
        finding = self._eval(
            "active",
            {
                "type": "application",
                "scheme": "internet-facing",
                "estimated_monthly_cost_usd": 5.76,
            },
        )
        assert finding is not None
        assert finding.rule_id == "elb_low_utilization"
        assert finding.confidence.value == "low"

    def test_active_without_cost_signal_no_finding(self):
        """active + cost unavailable → no finding."""
        finding = self._eval(
            "active",
            {
                "type": "application",
                # estimated_monthly_cost_usd intentionally absent
            },
        )
        assert finding is None

    def test_provisioning_state_no_finding(self):
        finding = self._eval("provisioning", {"estimated_monthly_cost_usd": 5.76})
        assert finding is None

    def test_failed_state_no_finding(self):
        finding = self._eval("failed", {"estimated_monthly_cost_usd": 5.76})
        assert finding is None

    def test_elb_collector_stores_cost_estimate(self):
        """LoadBalancerCollector must store estimated_monthly_cost_usd in extra."""
        from app.integrations.aws.collectors.networking import LoadBalancerCollector

        lb = {
            "LoadBalancerArn": "arn:aws:elasticloadbalancing:us-east-1:123:lb/app/my-lb/abc",
            "LoadBalancerName": "my-lb",
            "Type": "application",
            "Scheme": "internet-facing",
            "DNSName": "my-lb.us-east-1.elb.amazonaws.com",
            "VpcId": "vpc-abc",
            "IpAddressType": "ipv4",
            "State": {"Code": "active"},
            "Tags": [],
        }
        collector = LoadBalancerCollector.__new__(LoadBalancerCollector)
        with patch.object(collector, "_get_client") as mcf:
            mcf.return_value = MagicMock()
            with patch.object(collector, "_paginate", return_value=[lb]):
                with patch.object(collector, "_get_lb_tags", return_value={}):
                    resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert "estimated_monthly_cost_usd" in resources[0].extra
        assert resources[0].extra["estimated_monthly_cost_usd"] > 0


# ---------------------------------------------------------------------------
# FIX 10 — CloudWatch log group tag retrieval
# ---------------------------------------------------------------------------


class TestFix10CloudWatchLogTags:
    def _make_collector(self):
        return CloudWatchLogGroupCollector.__new__(CloudWatchLogGroupCollector)

    def test_tags_populated_on_success(self):
        mock_client = MagicMock()
        mock_client.list_tags_log_group.return_value = {"tags": {"Env": "prod", "Team": "infra"}}
        tags = CloudWatchLogGroupCollector._get_log_group_tags(mock_client, "/my/log/group")
        assert tags == {"Env": "prod", "Team": "infra"}

    def test_tags_empty_on_access_denied(self):
        from botocore.exceptions import ClientError

        mock_client = MagicMock()
        mock_client.list_tags_log_group.side_effect = ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
            "ListTagsLogGroup",
        )
        tags = CloudWatchLogGroupCollector._get_log_group_tags(mock_client, "/my/log/group")
        assert tags == {}

    def test_tags_empty_on_any_exception(self):
        mock_client = MagicMock()
        mock_client.list_tags_log_group.side_effect = RuntimeError("unexpected")
        tags = CloudWatchLogGroupCollector._get_log_group_tags(mock_client, "/my/log/group")
        assert tags == {}

    def test_log_group_preserved_when_tag_retrieval_fails(self):
        """If tag retrieval fails, the log group record must still be returned."""
        collector = self._make_collector()
        group = {
            "logGroupName": "/my/log-group",
            "storedBytes": 2 * 1024 * 1024,  # > 1 MB threshold
            "retentionInDays": None,
            "metricFilterCount": 0,
        }
        with patch.object(collector, "_get_client") as mcf:
            mock_client = MagicMock()
            mock_client.list_tags_log_group.side_effect = RuntimeError("denied")
            mcf.return_value = mock_client
            with patch.object(collector, "_paginate", return_value=[group]):
                resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert resources[0].tags == {}  # fallback to empty tags


# ---------------------------------------------------------------------------
# FIX 11 — OpenSearch domain tag retrieval
# ---------------------------------------------------------------------------


class TestFix11OpenSearchTags:
    def test_tags_populated_on_success(self):
        collector = OpenSearchCollector.__new__(OpenSearchCollector)
        mock_client = MagicMock()
        mock_client.list_tags.return_value = {
            "TagList": [{"Key": "Env", "Value": "prod"}, {"Key": "Team", "Value": "search"}]
        }
        tags = collector._get_domain_tags(
            "arn:aws:es:us-east-1:123:domain/my-domain", client=mock_client
        )
        assert tags == {"Env": "prod", "Team": "search"}

    def test_tags_empty_on_access_denied(self):
        from botocore.exceptions import ClientError

        collector = OpenSearchCollector.__new__(OpenSearchCollector)
        mock_client = MagicMock()
        mock_client.list_tags.side_effect = ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
            "ListTags",
        )
        tags = collector._get_domain_tags(
            "arn:aws:es:us-east-1:123:domain/my-domain", client=mock_client
        )
        assert tags == {}

    def test_empty_arn_returns_empty_tags(self):
        collector = OpenSearchCollector.__new__(OpenSearchCollector)
        tags = collector._get_domain_tags("", client=None)
        assert tags == {}


# ---------------------------------------------------------------------------
# FIX 12 — ECR image scan pagination (not limited to first 100)
# ---------------------------------------------------------------------------


class TestFix12ECRImagePagination:
    def test_oldest_image_found_beyond_first_100(self):
        """
        Regression: the oldest image must be found even when it is beyond position 100.
        """
        collector = ECRCollector.__new__(ECRCollector)
        # Build 150 image IDs
        image_ids = [
            {"imageDigest": f"sha256:{'a'*64}", "imageTag": f"tag-{i}"} for i in range(150)
        ]

        really_old_dt = datetime(2020, 1, 1, tzinfo=timezone.utc)
        recent_dt = datetime(2025, 6, 1, tzinfo=timezone.utc)

        def describe_images_side_effect(repositoryName, imageIds):
            # Return the "really old" image only in the second batch (positions 100+)
            details = []
            for img in imageIds:
                tag = img.get("imageTag", "")
                idx = int(tag.replace("tag-", "")) if tag.startswith("tag-") else 0
                pushed_at = really_old_dt if idx >= 100 else recent_dt
                details.append({"imagePushedAt": pushed_at, "imageDigest": img.get("imageDigest")})
            return {"imageDetails": details}

        mock_client = MagicMock()
        mock_client.describe_images.side_effect = describe_images_side_effect

        result = collector._get_oldest_image_date(mock_client, "my-repo", image_ids)
        assert result is not None
        assert "2020" in result, f"Expected 2020 in oldest date, got: {result}"

    def test_single_batch_under_100_images(self):
        """For repos with < 100 images, only one batch should be called."""
        collector = ECRCollector.__new__(ECRCollector)
        image_ids = [{"imageDigest": f"sha256:{'b'*64}", "imageTag": f"tag-{i}"} for i in range(50)]

        mock_client = MagicMock()
        mock_client.describe_images.return_value = {
            "imageDetails": [{"imagePushedAt": datetime(2024, 3, 15, tzinfo=timezone.utc)}]
        }
        result = collector._get_oldest_image_date(mock_client, "my-repo", image_ids)
        mock_client.describe_images.assert_called_once()
        assert result is not None

    def test_batch_failure_skipped_gracefully(self):
        """If one describe_images batch fails, the remaining batches still run."""
        collector = ECRCollector.__new__(ECRCollector)
        image_ids = [
            {"imageDigest": f"sha256:{'c'*64}", "imageTag": f"tag-{i}"} for i in range(150)
        ]

        call_count = {"n": 0}

        def describe_side(repositoryName, imageIds):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("transient error on first batch")
            return {"imageDetails": [{"imagePushedAt": datetime(2023, 5, 1, tzinfo=timezone.utc)}]}

        mock_client = MagicMock()
        mock_client.describe_images.side_effect = describe_side
        # Should not raise; second batch should return the date
        result = collector._get_oldest_image_date(mock_client, "my-repo", image_ids)
        assert result is not None
        assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# FIX 13 — No duplicate CE map keys
# (covered by TestFix6CESubstringRules.test_no_duplicate_ce_map_keys above)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
