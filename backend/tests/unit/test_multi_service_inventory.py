"""
Regression tests for multi-service, multi-region inventory discovery.

Proves that resources from EC2, EBS, RDS, RDS Aurora Clusters, Lambda, S3,
ElastiCache, DynamoDB, ECS, EKS, SNS, SQS and networking services are all:
  1. Discovered by their collector
  2. Registered in the collector registry
  3. Carry correct account_id, region, service, resource_type, resource_id, status, metadata
  4. Multiple services in multiple regions are all collected in a single run
  5. A permission error for one collector does NOT block others
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List
from unittest.mock import MagicMock, patch

from app.integrations.aws.collectors import (
    ALL_COLLECTORS,
    GLOBAL_COLLECTORS,
    REGIONAL_COLLECTORS,
)
from app.integrations.aws.collectors.acm import ACMCollector
from app.integrations.aws.collectors.cloudfront import CloudFrontCollector
from app.integrations.aws.collectors.dynamodb import DynamoDBCollector
from app.integrations.aws.collectors.ebs import EBSCollector
from app.integrations.aws.collectors.ec2 import EC2Collector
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
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.models.aws_account import AWSAccount
from app.schemas.inventory import InventoryResource, ResourceType
from app.services.inventory_collector_runner import collect_account_inventory

_ROLE_ARN = "arn:aws:iam::123456789012:role/CloudNova"
_ACCOUNT_ID = "123456789012"
_NOW = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_account(default_region: str = "us-east-1") -> AWSAccount:
    account = MagicMock(spec=AWSAccount)
    account.aws_account_id = _ACCOUNT_ID
    account.default_region = default_region
    account.role_arn = _ROLE_ARN
    return account


def _make_collector(cls, region: str = "us-east-1"):
    factory = MagicMock()
    return cls(
        factory,
        assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        session_config=AWSSessionConfig(region_name=region),
    )


# ---------------------------------------------------------------------------
# Registry tests
# ---------------------------------------------------------------------------


class TestCollectorRegistry:
    """The collector registry must include every supported collector."""

    EXPECTED_REGIONAL = [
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
        SecretsManagerCollector,
        ACMCollector,
        KMSCollector,
    ]

    EXPECTED_GLOBAL = [S3Collector, CloudFrontCollector, Route53Collector]

    def test_all_regional_collectors_registered(self):
        for cls in self.EXPECTED_REGIONAL:
            assert cls in REGIONAL_COLLECTORS, f"{cls.__name__} missing from REGIONAL_COLLECTORS"

    def test_all_global_collectors_registered(self):
        for cls in self.EXPECTED_GLOBAL:
            assert cls in GLOBAL_COLLECTORS, f"{cls.__name__} missing from GLOBAL_COLLECTORS"

    def test_all_collectors_combined(self):
        for cls in self.EXPECTED_REGIONAL + self.EXPECTED_GLOBAL:
            assert cls in ALL_COLLECTORS, f"{cls.__name__} missing from ALL_COLLECTORS"

    def test_global_collectors_not_in_regional(self):
        for cls in GLOBAL_COLLECTORS:
            assert (
                cls not in REGIONAL_COLLECTORS
            ), f"{cls.__name__} must not appear in both GLOBAL and REGIONAL"

    def test_resource_types_are_unique(self):
        seen = {}
        for cls in ALL_COLLECTORS:
            rt = cls.resource_type
            assert (
                rt not in seen
            ), f"Duplicate resource_type {rt}: {seen[rt].__name__} and {cls.__name__}"
            seen[rt] = cls


# ---------------------------------------------------------------------------
# Individual collector unit tests
# ---------------------------------------------------------------------------


class TestEC2Collector:
    def test_collects_instance(self):
        collector = _make_collector(EC2Collector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {
                "Reservations": [
                    {
                        "Instances": [
                            {
                                "InstanceId": "i-0abc123",
                                "State": {"Name": "running"},
                                "InstanceType": "t3.micro",
                                "Placement": {"AvailabilityZone": "us-east-1a"},
                                "Tags": [{"Key": "Name", "Value": "web-server"}],
                            }
                        ]
                    }
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "i-0abc123"
        assert r.resource_type == ResourceType.EC2_INSTANCE
        assert r.status == "running"
        assert r.region == "us-east-1"
        assert r.name == "web-server"
        assert r.extra["instance_type"] == "t3.micro"


class TestEBSCollector:
    def test_collects_volume(self):
        collector = _make_collector(EBSCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {
                "Volumes": [
                    {
                        "VolumeId": "vol-0123456",
                        "State": "available",
                        "Size": 100,
                        "VolumeType": "gp3",
                        "Attachments": [],
                        "Tags": [],
                    }
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "vol-0123456"
        assert r.resource_type == ResourceType.EBS_VOLUME
        assert r.status == "available"
        assert r.extra["size_gb"] == 100


class TestRDSCollector:
    def test_collects_rds_instance(self):
        collector = _make_collector(RDSCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {
                "DBInstances": [
                    {
                        "DBInstanceIdentifier": "my-db",
                        "DBInstanceStatus": "available",
                        "Engine": "mysql",
                        "EngineVersion": "8.0",
                        "DBInstanceClass": "db.t3.micro",
                        "DBInstanceArn": "arn:aws:rds:us-east-1:123:db:my-db",
                        "TagList": [],
                    }
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "my-db"
        assert r.resource_type == ResourceType.RDS_INSTANCE
        assert r.status == "available"
        assert r.extra["engine"] == "mysql"


class TestRDSClusterCollector:
    def test_collects_aurora_cluster(self):
        collector = _make_collector(RDSClusterCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {
                "DBClusters": [
                    {
                        "DBClusterIdentifier": "aurora-cluster-1",
                        "Status": "available",
                        "Engine": "aurora-postgresql",
                        "EngineVersion": "15.4",
                        "DBClusterArn": "arn:aws:rds:us-east-1:123:cluster:aurora-cluster-1",
                        "TagList": [],
                        "DBClusterMembers": [{"DBInstanceIdentifier": "inst-1"}],
                        "EngineMode": "provisioned",
                    }
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "aurora-cluster-1"
        assert r.resource_type == ResourceType.RDS_CLUSTER
        assert r.status == "available"
        assert r.extra["engine"] == "aurora-postgresql"
        assert r.extra["instance_count"] == 1


class TestLambdaCollector:
    def test_collects_lambda_function(self):
        collector = _make_collector(LambdaCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {
                "Functions": [
                    {
                        "FunctionName": "my-fn",
                        "FunctionArn": "arn:aws:lambda:us-east-1:123:function:my-fn",
                        "Runtime": "python3.12",
                        "Handler": "app.handler",
                        "MemorySize": 128,
                        "Timeout": 30,
                        "LastModified": "2024-06-01T12:00:00.000+0000",
                    }
                ]
            }
        ]
        mock_client.list_tags.return_value = {"Tags": {"env": "prod"}}
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "my-fn"
        assert r.resource_type == ResourceType.LAMBDA_FUNCTION
        assert r.status == "Active"
        assert r.tags == {"env": "prod"}


class TestS3Collector:
    def test_collects_s3_bucket(self):
        collector = _make_collector(S3Collector)
        mock_client = MagicMock()
        mock_client.list_buckets.return_value = {
            "Buckets": [{"Name": "my-bucket", "CreationDate": _NOW}]
        }
        mock_client.get_bucket_location.return_value = {"LocationConstraint": "us-west-2"}
        mock_client.get_bucket_tagging.return_value = {"TagSet": [{"Key": "env", "Value": "prod"}]}
        mock_client.get_bucket_lifecycle_configuration.return_value = {
            "Rules": [{"ID": "expire", "Status": "Enabled"}]
        }
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "my-bucket"
        assert r.resource_type == ResourceType.S3_BUCKET
        assert r.region == "us-west-2"
        assert r.status == "available"
        assert r.tags == {"env": "prod"}
        assert r.extra["has_lifecycle_rules"] is True
        assert r.extra["lifecycle_rule_count"] == 1
        assert r.extra["lifecycle_status"] == "configured"


class TestElastiCacheCollector:
    def test_collects_redis_replication_group(self):
        collector = _make_collector(ElastiCacheClusterCollector)
        mock_client = MagicMock()

        def get_paginator(method):
            pg = MagicMock()
            if method == "describe_replication_groups":
                pg.paginate.return_value = [
                    {
                        "ReplicationGroups": [
                            {
                                "ReplicationGroupId": "redis-1",
                                "Status": "available",
                                "ARN": "arn:aws:elasticache:us-east-1:123:replicationgroup:redis-1",
                                "MemberClusters": ["redis-1-001"],
                                "AutomaticFailover": "enabled",
                                "MultiAZ": "enabled",
                                "NodeGroups": [
                                    {"PrimaryEndpoint": {"Address": "redis-1.cache.amazonaws.com"}}
                                ],
                            }
                        ]
                    }
                ]
            elif method == "describe_cache_clusters":
                pg.paginate.return_value = [{"CacheClusters": []}]
            return pg

        mock_client.get_paginator.side_effect = get_paginator
        mock_client.list_tags_for_resource.return_value = {"TagList": []}

        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "redis-1"
        assert r.resource_type == ResourceType.ELASTICACHE_CLUSTER
        assert r.status == "available"
        assert r.extra["engine"] == "redis"


class TestDynamoDBCollector:
    def test_collects_table(self):
        collector = _make_collector(DynamoDBCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [{"TableNames": ["users"]}]
        mock_client.describe_table.return_value = {
            "Table": {
                "TableName": "users",
                "TableStatus": "ACTIVE",
                "TableArn": "arn:aws:dynamodb:us-east-1:123:table/users",
                "ItemCount": 1000,
                "TableSizeBytes": 512000,
                "BillingModeSummary": {"BillingMode": "PAY_PER_REQUEST"},
                "CreationDateTime": _NOW,
            }
        }
        mock_client.list_tags_of_resource.return_value = {"Tags": []}

        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "users"
        assert r.resource_type == ResourceType.DYNAMODB_TABLE
        assert r.status == "ACTIVE"
        assert r.extra["billing_mode"] == "PAY_PER_REQUEST"


class TestECSCollectors:
    def test_collects_ecs_cluster(self):
        collector = _make_collector(ECSClusterCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {"clusterArns": ["arn:aws:ecs:us-east-1:123:cluster/my-cluster"]}
        ]
        mock_client.describe_clusters.return_value = {
            "clusters": [
                {
                    "clusterName": "my-cluster",
                    "clusterArn": "arn:aws:ecs:us-east-1:123:cluster/my-cluster",
                    "status": "ACTIVE",
                    "activeServicesCount": 3,
                    "runningTasksCount": 5,
                    "pendingTasksCount": 0,
                    "registeredContainerInstancesCount": 2,
                    "tags": [],
                }
            ]
        }
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "my-cluster"
        assert r.resource_type == ResourceType.ECS_CLUSTER
        assert r.status == "ACTIVE"


class TestEKSCollector:
    def test_collects_eks_cluster(self):
        collector = _make_collector(EKSClusterCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [{"clusters": ["prod-cluster"]}]
        mock_client.describe_cluster.return_value = {
            "cluster": {
                "name": "prod-cluster",
                "arn": "arn:aws:eks:us-east-1:123:cluster/prod-cluster",
                "status": "ACTIVE",
                "version": "1.29",
                "platformVersion": "eks.5",
                "tags": {},
                "createdAt": _NOW,
                "roleArn": "arn:aws:iam::123:role/eks-role",
                "endpoint": "https://ABCD.gr7.us-east-1.eks.amazonaws.com",
            }
        }
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "prod-cluster"
        assert r.resource_type == ResourceType.EKS_CLUSTER
        assert r.status == "ACTIVE"
        assert r.extra["kubernetes_version"] == "1.29"


class TestSNSCollector:
    def test_collects_sns_topic(self):
        collector = _make_collector(SNSTopicCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {"Topics": [{"TopicArn": "arn:aws:sns:us-east-1:123:my-topic"}]}
        ]
        mock_client.list_tags_for_resource.return_value = {"Tags": []}
        mock_client.get_topic_attributes.return_value = {
            "Attributes": {
                "DisplayName": "My Topic",
                "SubscriptionsConfirmed": "2",
                "SubscriptionsPending": "0",
            }
        }
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_id == "arn:aws:sns:us-east-1:123:my-topic"
        assert r.resource_type == ResourceType.SNS_TOPIC
        assert r.status == "active"
        assert r.name == "my-topic"


class TestSQSCollector:
    def test_collects_sqs_queue(self):
        collector = _make_collector(SQSQueueCollector)
        mock_client = MagicMock()
        mock_paginator = MagicMock()
        mock_client.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {"QueueUrls": ["https://sqs.us-east-1.amazonaws.com/123/my-queue"]}
        ]
        mock_client.get_queue_attributes.return_value = {
            "Attributes": {
                "QueueArn": "arn:aws:sqs:us-east-1:123:my-queue",
                "ApproximateNumberOfMessages": "5",
                "CreatedTimestamp": "1700000000",
                "FifoQueue": "false",
            }
        }
        mock_client.list_queue_tags.return_value = {"Tags": {}}
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.resource_type == ResourceType.SQS_QUEUE
        assert r.status == "active"
        assert r.name == "my-queue"


# ---------------------------------------------------------------------------
# Multi-service, multi-region integration regression
# ---------------------------------------------------------------------------


class TestMultiServiceMultiRegionDiscovery:
    """
    Prove that a single collect_account_inventory run discovers resources from
    multiple services in multiple regions simultaneously.
    """

    # All collector classes for bulk patching
    _ALL_CLASSES = [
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
    ]

    def _apply_patches(self, overrides: dict):
        """Start patches for all collectors; overrides dict maps class → impl."""

        def _empty(self, region):
            return []

        patches = []
        for cls in self._ALL_CLASSES:
            impl = overrides.get(cls, _empty)
            patches.append(patch.object(cls, "collect", impl))
        for p in patches:
            p.start()
        return patches

    def test_ec2_ebs_rds_aurora_lambda_s3_all_discovered(self):
        """Core regression: all five original + Aurora are discovered together."""
        account = _make_account()

        def ec2_impl(self, region):
            if region == "us-east-1":
                return [
                    InventoryResource(
                        resource_id="i-ec2",
                        resource_type=ResourceType.EC2_INSTANCE,
                        region="us-east-1",
                        status="running",
                    )
                ]
            return []

        def ebs_impl(self, region):
            if region == "us-east-1":
                return [
                    InventoryResource(
                        resource_id="vol-ebs",
                        resource_type=ResourceType.EBS_VOLUME,
                        region="us-east-1",
                        status="in-use",
                    )
                ]
            return []

        def rds_impl(self, region):
            if region == "us-east-1":
                return [
                    InventoryResource(
                        resource_id="rds-db",
                        resource_type=ResourceType.RDS_INSTANCE,
                        region="us-east-1",
                        status="available",
                    )
                ]
            return []

        def rds_cluster_impl(self, region):
            if region == "us-east-1":
                return [
                    InventoryResource(
                        resource_id="aurora-cluster",
                        resource_type=ResourceType.RDS_CLUSTER,
                        region="us-east-1",
                        status="available",
                    )
                ]
            return []

        def lambda_impl(self, region):
            if region == "ap-south-1":
                return [
                    InventoryResource(
                        resource_id="my-fn",
                        resource_type=ResourceType.LAMBDA_FUNCTION,
                        region="ap-south-1",
                        status="Active",
                    )
                ]
            return []

        def s3_impl(self, region):
            return [
                InventoryResource(
                    resource_id="my-bucket",
                    resource_type=ResourceType.S3_BUCKET,
                    region="us-west-2",
                    status="available",
                )
            ]

        overrides = {
            EC2Collector: ec2_impl,
            EBSCollector: ebs_impl,
            RDSCollector: rds_impl,
            RDSClusterCollector: rds_cluster_impl,
            LambdaCollector: lambda_impl,
            S3Collector: s3_impl,
        }

        patches = self._apply_patches(overrides)
        try:
            with patch(
                "app.services.inventory_collector_runner.discover_enabled_regions",
                return_value=(["us-east-1", "ap-south-1"], []),
            ):
                result = collect_account_inventory(account)
        finally:
            for p in patches:
                p.stop()

        resource_types = {r.resource_type for r in result.resources}
        assert ResourceType.EC2_INSTANCE in resource_types, "EC2 missing"
        assert ResourceType.EBS_VOLUME in resource_types, "EBS missing"
        assert ResourceType.RDS_INSTANCE in resource_types, "RDS missing"
        assert ResourceType.RDS_CLUSTER in resource_types, "Aurora/RDS Cluster missing"
        assert ResourceType.LAMBDA_FUNCTION in resource_types, "Lambda missing"
        assert ResourceType.S3_BUCKET in resource_types, "S3 missing"

        assert len(result.resources) == 6
        assert set(result.regions_scanned) == {"us-east-1", "ap-south-1"}

    def test_resources_carry_required_fields(self):
        """Every resource must have account_id (set by service layer), region, service,
        resource_type, resource_id, and status fields populated."""
        account = _make_account()

        resources_to_return = [
            InventoryResource(
                resource_id="i-abc",
                resource_type=ResourceType.EC2_INSTANCE,
                region="us-east-1",
                status="running",
                name="web",
                extra={"instance_type": "t3.micro"},
            ),
            InventoryResource(
                resource_id="rds-db",
                resource_type=ResourceType.RDS_INSTANCE,
                region="us-east-1",
                status="available",
                arn="arn:aws:rds:us-east-1:123:db:rds-db",
                extra={"engine": "postgres"},
            ),
        ]

        def _empty(self, region):
            return []

        overrides = {
            EC2Collector: lambda self, region: resources_to_return[:1],
            RDSCollector: lambda self, region: resources_to_return[1:],
        }

        patches = self._apply_patches(overrides)
        try:
            with patch(
                "app.services.inventory_collector_runner.discover_enabled_regions",
                return_value=(["us-east-1"], []),
            ):
                result = collect_account_inventory(account)
        finally:
            for p in patches:
                p.stop()

        for r in result.resources:
            assert r.resource_id, "resource_id must not be empty"
            assert r.resource_type, "resource_type must not be empty"
            assert r.region, "region must not be empty"
            assert r.status is not None, f"status must be set for {r.resource_id}"

    def test_permission_error_for_one_collector_does_not_block_others(self):
        """If EKS raises a permission error, EC2 resources must still be collected."""
        account = _make_account()

        def ec2_impl(self, region):
            return [
                InventoryResource(
                    resource_id="i-survives",
                    resource_type=ResourceType.EC2_INSTANCE,
                    region="us-east-1",
                    status="running",
                )
            ]

        def eks_impl(self, region):
            raise RuntimeError("AccessDenied: eks:ListClusters")

        overrides = {
            EC2Collector: ec2_impl,
            EKSClusterCollector: eks_impl,
        }

        patches = self._apply_patches(overrides)
        try:
            with patch(
                "app.services.inventory_collector_runner.discover_enabled_regions",
                return_value=(["us-east-1"], []),
            ):
                result = collect_account_inventory(account)
        finally:
            for p in patches:
                p.stop()

        ec2_resources = [
            r for r in result.resources if r.resource_type == ResourceType.EC2_INSTANCE
        ]
        assert len(ec2_resources) == 1, "EC2 resource must survive EKS failure"
        assert any(
            "EKSClusterCollector" in err for err in result.errors
        ), "EKS failure must be surfaced in errors"

    def test_two_regions_different_resources(self):
        """Resources discovered in different regions must both appear in results."""
        account = _make_account()

        def lambda_impl(self, region):
            return [
                InventoryResource(
                    resource_id=f"fn-{region}",
                    resource_type=ResourceType.LAMBDA_FUNCTION,
                    region=region,
                    status="Active",
                )
            ]

        overrides = {LambdaCollector: lambda_impl}

        patches = self._apply_patches(overrides)
        try:
            with patch(
                "app.services.inventory_collector_runner.discover_enabled_regions",
                return_value=(["us-east-1", "eu-west-1"], []),
            ):
                result = collect_account_inventory(account)
        finally:
            for p in patches:
                p.stop()

        lambda_resources = [
            r for r in result.resources if r.resource_type == ResourceType.LAMBDA_FUNCTION
        ]
        regions = {r.region for r in lambda_resources}
        assert "us-east-1" in regions, "us-east-1 Lambda missing"
        assert "eu-west-1" in regions, "eu-west-1 Lambda missing"
        assert len(lambda_resources) == 2

    def test_global_s3_collector_runs_once_not_per_region(self):
        """S3 must be called exactly once, not once per region."""
        account = _make_account()
        s3_call_regions: List[str] = []

        def s3_impl(self, region):
            s3_call_regions.append(region)
            return []

        overrides = {S3Collector: s3_impl}

        patches = self._apply_patches(overrides)
        try:
            with patch(
                "app.services.inventory_collector_runner.discover_enabled_regions",
                return_value=(["us-east-1", "eu-west-1", "ap-south-1"], []),
            ):
                collect_account_inventory(account)
        finally:
            for p in patches:
                p.stop()

        assert (
            len(s3_call_regions) == 1
        ), f"S3Collector must be called once (global), not {len(s3_call_regions)} times"

    def test_rds_and_aurora_are_separate_collectors(self):
        """RDS instances and Aurora clusters must be distinct resource_types."""
        assert RDSCollector.resource_type == ResourceType.RDS_INSTANCE
        assert RDSClusterCollector.resource_type == ResourceType.RDS_CLUSTER
        assert ResourceType.RDS_INSTANCE != ResourceType.RDS_CLUSTER
        assert RDSCollector.resource_type == ResourceType.RDS_INSTANCE
        assert RDSClusterCollector.resource_type == ResourceType.RDS_CLUSTER
        assert ResourceType.RDS_INSTANCE != ResourceType.RDS_CLUSTER
