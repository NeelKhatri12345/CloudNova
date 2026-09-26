"""
Unit tests for multi-region inventory collection.
"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from app.integrations.aws.collectors.acm import ACMCollector
from app.integrations.aws.collectors.cloudfront import CloudFrontCollector
from app.integrations.aws.collectors.cloudwatch_log_groups import CloudWatchLogGroupCollector
from app.integrations.aws.collectors.dynamodb import DynamoDBCollector
from app.integrations.aws.collectors.ebs import EBSCollector
from app.integrations.aws.collectors.ebs_snapshot import EBSSnapshotCollector
from app.integrations.aws.collectors.ec2 import EC2Collector
from app.integrations.aws.collectors.ecr import ECRCollector
from app.integrations.aws.collectors.ecs import ECSClusterCollector, ECSServiceCollector
from app.integrations.aws.collectors.eks import EKSClusterCollector
from app.integrations.aws.collectors.elasticache import ElastiCacheClusterCollector
from app.integrations.aws.collectors.kms import KMSCollector
from app.integrations.aws.collectors.lambda_fn import LambdaCollector
from app.integrations.aws.collectors.networking import (
    ElasticIPCollector,
    LoadBalancerCollector,
    NatGatewayCollector,
)
from app.integrations.aws.collectors.opensearch import OpenSearchCollector
from app.integrations.aws.collectors.rds import RDSCollector
from app.integrations.aws.collectors.rds_cluster import RDSClusterCollector
from app.integrations.aws.collectors.route53 import Route53Collector
from app.integrations.aws.collectors.s3 import S3Collector
from app.integrations.aws.collectors.secretsmanager import SecretsManagerCollector
from app.integrations.aws.collectors.sns import SNSTopicCollector
from app.integrations.aws.collectors.sqs import SQSQueueCollector
from app.integrations.aws.collectors.vpc import (
    SecurityGroupCollector,
    SubnetCollector,
    VPCCollector,
)
from app.models.aws_account import AWSAccount
from app.schemas.inventory import InventoryResource, ResourceType
from app.services.inventory_collector_runner import (
    collect_account_inventory,
    discover_enabled_regions,
)

# All collector classes that must be patched in tests so real AWS calls are
# never made. Keep this list in sync with ALL_COLLECTORS in the registry.
_ALL_COLLECTOR_CLASSES = [
    EC2Collector,
    EBSCollector,
    RDSCollector,
    RDSClusterCollector,
    ElastiCacheClusterCollector,
    DynamoDBCollector,
    LambdaCollector,
    ECSClusterCollector,
    ECSServiceCollector,
    EKSClusterCollector,
    SNSTopicCollector,
    SQSQueueCollector,
    VPCCollector,
    SubnetCollector,
    SecurityGroupCollector,
    ElasticIPCollector,
    NatGatewayCollector,
    LoadBalancerCollector,
    S3Collector,
    CloudFrontCollector,
    Route53Collector,
    SecretsManagerCollector,
    ACMCollector,
    KMSCollector,
    # New collectors added in multi-service expansion
    EBSSnapshotCollector,
    ECRCollector,
    CloudWatchLogGroupCollector,
    OpenSearchCollector,
]


def _make_account(
    *,
    aws_account_id: str = "476646938431",
    default_region: str = "ap-south-1",
    role_arn: str = "arn:aws:iam::476646938431:role/CloudNovaAccessRole",
) -> AWSAccount:
    account = MagicMock(spec=AWSAccount)
    account.aws_account_id = aws_account_id
    account.default_region = default_region
    account.role_arn = role_arn
    return account


@contextmanager
def _patch_collectors(ec2_impl):
    """Patch ALL collector classes; EC2 uses custom impl, all others return []."""

    def _empty(self, region: str):
        return []

    patches = []
    for cls in _ALL_COLLECTOR_CLASSES:
        impl = ec2_impl if cls is EC2Collector else _empty
        patches.append(patch.object(cls, "collect", impl))

    for p in patches:
        p.start()
    try:
        yield
    finally:
        for p in patches:
            p.stop()


def test_discover_enabled_regions_filters_opt_in_not_required():
    client_factory = MagicMock()
    assume_cfg = MagicMock()

    with patch(
        "app.services.inventory_collector_runner.EC2Service.describe_regions",
        return_value=[
            {"region_name": "ap-south-1", "opt_in_status": "opt-in-not-required"},
            {"region_name": "us-east-1", "opt_in_status": "opt-in-not-required"},
            {"region_name": "eu-central-2", "opt_in_status": "not-opted-in"},
        ],
    ):
        regions, errors = discover_enabled_regions(
            client_factory,
            assume_cfg,
            "ap-south-1",
        )

    assert regions == ["ap-south-1", "us-east-1"]
    assert errors == []


def test_discover_enabled_regions_falls_back_on_failure():
    client_factory = MagicMock()
    assume_cfg = MagicMock()

    with patch(
        "app.services.inventory_collector_runner.EC2Service.describe_regions",
        side_effect=RuntimeError("AccessDenied"),
    ):
        regions, errors = discover_enabled_regions(
            client_factory,
            assume_cfg,
            "ap-south-1",
        )

    from app.services.inventory_collector_runner import DEFAULT_FALLBACK_REGIONS

    expected = sorted(list(set(DEFAULT_FALLBACK_REGIONS + ["ap-south-1"])))
    assert regions == expected
    assert len(errors) == 1
    assert "Region discovery failed" in errors[0]


def test_collect_account_inventory_scans_all_enabled_regions():
    account = _make_account()

    def ec2_collect(self, region: str):
        if region == "us-east-1":
            return [
                InventoryResource(
                    resource_id="i-1234567890abcdef0",
                    resource_type=ResourceType.EC2_INSTANCE,
                    name="web-server",
                    region="us-east-1",
                    status="running",
                )
            ]
        return []

    with patch(
        "app.services.inventory_collector_runner.discover_enabled_regions",
        return_value=(["ap-south-1", "us-east-1"], []),
    ), _patch_collectors(ec2_collect):
        result = collect_account_inventory(account)

    assert len(result.resources) == 1
    assert result.resources[0].resource_id == "i-1234567890abcdef0"
    assert result.resources[0].region == "us-east-1"
    assert result.regions_scanned == ["ap-south-1", "us-east-1"]


def test_collect_account_inventory_honors_region_override():
    account = _make_account()

    def ec2_collect(self, region: str):
        if region == "ap-south-1":
            return [
                InventoryResource(
                    resource_id="i-ap-south-only",
                    resource_type=ResourceType.EC2_INSTANCE,
                    name="local",
                    region="ap-south-1",
                    status="running",
                )
            ]
        return []

    with patch(
        "app.services.inventory_collector_runner.discover_enabled_regions",
    ) as discover_mock, _patch_collectors(ec2_collect):
        result = collect_account_inventory(
            account,
            region_override="ap-south-1",
        )

    discover_mock.assert_not_called()
    assert result.regions_scanned == ["ap-south-1"]
    assert len(result.resources) == 1
    assert result.resources[0].region == "ap-south-1"


def test_collect_account_inventory_continues_after_region_error():
    account = _make_account()

    def ec2_collect(self, region: str):
        if region == "eu-west-1":
            raise RuntimeError("AccessDenied")
        if region == "us-east-1":
            return [
                InventoryResource(
                    resource_id="i-abc",
                    resource_type=ResourceType.EC2_INSTANCE,
                    region="us-east-1",
                )
            ]
        return []

    with patch(
        "app.services.inventory_collector_runner.discover_enabled_regions",
        return_value=(["us-east-1", "eu-west-1"], []),
    ), _patch_collectors(ec2_collect):
        result = collect_account_inventory(account)

    assert len(result.resources) == 1
    assert result.resources[0].region == "us-east-1"
    assert any("eu-west-1" in err for err in result.errors)


def test_discover_enabled_regions_tries_us_east_1_first():
    client_factory = MagicMock()
    assume_cfg = MagicMock()

    with patch(
        "app.services.inventory_collector_runner.EC2Service.describe_regions"
    ) as mock_describe:
        mock_describe.return_value = [
            {"region_name": "us-east-1", "opt_in_status": "opt-in-not-required"}
        ]
        regions, errors = discover_enabled_regions(
            client_factory,
            assume_cfg,
            "ap-south-1",
        )

    assert regions == ["us-east-1"]
    assert errors == []


def test_collect_account_inventory_lambda_failure_does_not_stop_other_regions():
    account = _make_account()

    def lambda_collect(self, region: str):
        if region == "eu-west-1":
            raise RuntimeError("AccessDenied")
        if region == "us-east-1":
            return [
                InventoryResource(
                    resource_id="my-fn",
                    resource_type=ResourceType.LAMBDA_FUNCTION,
                    name="my-fn",
                    region="us-east-1",
                    status="Active",
                )
            ]
        return []

    def _empty(self, region):
        return []

    extra_patches = [
        patch.object(cls, "collect", _empty)
        for cls in _ALL_COLLECTOR_CLASSES
        if cls not in (EC2Collector, LambdaCollector)
    ]
    for p in extra_patches:
        p.start()
    try:
        with patch(
            "app.services.inventory_collector_runner.discover_enabled_regions",
            return_value=(["us-east-1", "eu-west-1"], []),
        ), patch.object(EC2Collector, "collect", lambda self, region: []), patch.object(
            LambdaCollector, "collect", lambda_collect
        ):
            result = collect_account_inventory(account)
    finally:
        for p in extra_patches:
            p.stop()

    assert len(result.resources) == 1
    assert result.resources[0].resource_type == ResourceType.LAMBDA_FUNCTION
    assert result.resources[0].region == "us-east-1"
    assert any("eu-west-1" in err for err in result.errors)


def test_collect_account_inventory_invokes_lambda_collector_per_region():
    account = _make_account()
    scanned_regions: list[str] = []

    def lambda_collect(self, region: str):
        scanned_regions.append(region)
        return []

    def _empty(self, region):
        return []

    extra_patches = [
        patch.object(cls, "collect", _empty)
        for cls in _ALL_COLLECTOR_CLASSES
        if cls not in (LambdaCollector,)
    ]
    for p in extra_patches:
        p.start()
    try:
        with patch(
            "app.services.inventory_collector_runner.discover_enabled_regions",
            return_value=(["us-east-1", "ap-south-1"], []),
        ), patch.object(LambdaCollector, "collect", lambda_collect):
            collect_account_inventory(account)
    finally:
        for p in extra_patches:
            p.stop()

    assert scanned_regions == ["us-east-1", "ap-south-1"]


def test_successful_regions_by_type_excludes_failed_regions():
    account = _make_account()

    def ec2_collect(self, region: str):
        if region == "eu-west-1":
            raise RuntimeError("AccessDenied")
        if region == "us-east-1":
            return [
                InventoryResource(
                    resource_id="i-abc",
                    resource_type=ResourceType.EC2_INSTANCE,
                    region="us-east-1",
                )
            ]
        return []

    with patch(
        "app.services.inventory_collector_runner.discover_enabled_regions",
        return_value=(["us-east-1", "eu-west-1"], []),
    ), _patch_collectors(ec2_collect):
        result = collect_account_inventory(account)

    assert result.successful_regions_by_type[ResourceType.EC2_INSTANCE.value] == ["us-east-1"]
    assert result.successful_regions_by_type[ResourceType.RDS_INSTANCE.value] == [
        "us-east-1",
        "eu-west-1",
    ]
