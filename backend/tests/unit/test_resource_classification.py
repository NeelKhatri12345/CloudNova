"""
Regression tests for resource classification / normalization.

Proves:
  1. _service_from_resource_type produces correct semantic service names
  2. EC2 API-based collectors (VPC, Subnet, SG, EIP, NAT GW) are NOT labelled "ec2"
  3. resource_category and billable are injected into resource_metadata
  4. is_default metadata is set correctly for VPC, Subnet, SecurityGroup
  5. Default resources remain visible in inventory (not filtered out)
  6. The RESOURCE_TYPE_SERVICE_MAP covers every ResourceType enum value
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.inventory import (
    RESOURCE_TYPE_BILLABLE_MAP,
    RESOURCE_TYPE_CATEGORY_MAP,
    RESOURCE_TYPE_SERVICE_MAP,
    InventoryResource,
    ResourceType,
)
from app.services.inventory_collector_runner import InventoryCollectionResult
from app.services.inventory_service import InventoryService, _service_from_resource_type

_NOW = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 1. _service_from_resource_type — unit tests
# ---------------------------------------------------------------------------


class TestServiceFromResourceType:
    """Ensure the normalization function maps every resource_type correctly."""

    # Compute — simple cases that were always correct
    def test_ec2_instance_maps_to_ec2(self):
        assert _service_from_resource_type("ec2:instance") == "ec2"

    def test_ebs_volume_maps_to_ebs(self):
        assert _service_from_resource_type("ebs:volume") == "ebs"

    def test_lambda_maps_to_lambda(self):
        assert _service_from_resource_type("lambda:function") == "lambda"

    def test_rds_instance_maps_to_rds(self):
        assert _service_from_resource_type("rds:instance") == "rds"

    def test_rds_cluster_maps_to_rds(self):
        assert _service_from_resource_type("rds:cluster") == "rds"

    def test_s3_maps_to_s3(self):
        assert _service_from_resource_type("s3:bucket") == "s3"

    # Networking — the broken cases that previously returned "ec2"
    def test_vpc_does_NOT_map_to_ec2(self):
        result = _service_from_resource_type("ec2:vpc")
        assert result == "vpc", f"ec2:vpc must be 'vpc', not '{result}'"

    def test_subnet_does_NOT_map_to_ec2(self):
        result = _service_from_resource_type("ec2:subnet")
        assert result == "vpc", f"ec2:subnet must be 'vpc', not '{result}'"

    def test_security_group_does_NOT_map_to_ec2(self):
        result = _service_from_resource_type("ec2:security-group")
        assert (
            result == "security-group"
        ), f"ec2:security-group must be 'security-group', not '{result}'"

    def test_elastic_ip_does_NOT_map_to_ec2(self):
        result = _service_from_resource_type("ec2:eip")
        assert result == "networking", f"ec2:eip must be 'networking', not '{result}'"

    def test_nat_gateway_does_NOT_map_to_ec2(self):
        result = _service_from_resource_type("ec2:nat-gateway")
        assert result == "networking", f"ec2:nat-gateway must be 'networking', not '{result}'"

    def test_load_balancer_maps_to_networking(self):
        result = _service_from_resource_type("elbv2:load-balancer")
        assert result == "networking", f"elbv2:load-balancer must be 'networking', not '{result}'"

    # Other services
    def test_ecs_cluster_maps_to_ecs(self):
        assert _service_from_resource_type("ecs:cluster") == "ecs"

    def test_eks_cluster_maps_to_eks(self):
        assert _service_from_resource_type("eks:cluster") == "eks"

    def test_dynamodb_maps_to_dynamodb(self):
        assert _service_from_resource_type("dynamodb:table") == "dynamodb"

    def test_cloudfront_maps_to_cloudfront(self):
        assert _service_from_resource_type("cloudfront:distribution") == "cloudfront"

    def test_route53_maps_to_route53(self):
        assert _service_from_resource_type("route53:hosted-zone") == "route53"

    def test_kms_maps_to_kms(self):
        assert _service_from_resource_type("kms:key") == "kms"

    def test_unknown_type_falls_back_to_prefix(self):
        """Unknown types fall back gracefully to prefix-split."""
        assert _service_from_resource_type("newservice:widget") == "newservice"
        assert _service_from_resource_type("nocolon") == "nocolon"


# ---------------------------------------------------------------------------
# 2. RESOURCE_TYPE_SERVICE_MAP coverage — every ResourceType must be mapped
# ---------------------------------------------------------------------------


class TestResourceTypeMapCoverage:
    """Every ResourceType enum value must appear in every classification map."""

    def test_service_map_covers_all_resource_types(self):
        for rt in ResourceType:
            assert rt.value in RESOURCE_TYPE_SERVICE_MAP, (
                f"ResourceType.{rt.name} ({rt.value!r}) missing from "
                f"RESOURCE_TYPE_SERVICE_MAP in schemas/inventory.py"
            )

    def test_category_map_covers_all_resource_types(self):
        for rt in ResourceType:
            assert rt.value in RESOURCE_TYPE_CATEGORY_MAP, (
                f"ResourceType.{rt.name} ({rt.value!r}) missing from "
                f"RESOURCE_TYPE_CATEGORY_MAP in schemas/inventory.py"
            )

    def test_billable_map_covers_all_resource_types(self):
        for rt in ResourceType:
            assert rt.value in RESOURCE_TYPE_BILLABLE_MAP, (
                f"ResourceType.{rt.name} ({rt.value!r}) missing from "
                f"RESOURCE_TYPE_BILLABLE_MAP in schemas/inventory.py"
            )

    def test_networking_resources_never_map_to_ec2_service(self):
        """Guard: no networking resource_type may produce 'ec2' as service."""
        networking_types = [
            ResourceType.VPC,
            ResourceType.SUBNET,
            ResourceType.SECURITY_GROUP,
            ResourceType.ELASTIC_IP,
            ResourceType.NAT_GATEWAY,
            ResourceType.LOAD_BALANCER,
        ]
        for rt in networking_types:
            svc = RESOURCE_TYPE_SERVICE_MAP[rt.value]
            assert svc != "ec2", f"ResourceType.{rt.name} maps to 'ec2' but must NOT"

    def test_free_resources_are_not_billable(self):
        """VPC, Subnet, SG are free AWS constructs."""
        assert RESOURCE_TYPE_BILLABLE_MAP[ResourceType.VPC.value] is False
        assert RESOURCE_TYPE_BILLABLE_MAP[ResourceType.SUBNET.value] is False
        assert RESOURCE_TYPE_BILLABLE_MAP[ResourceType.SECURITY_GROUP.value] is False


# ---------------------------------------------------------------------------
# 3. _resource_to_row — classification metadata injection
# ---------------------------------------------------------------------------


class TestResourceToRowClassification:
    """Verify that resource_to_row injects resource_category and billable."""

    def _make_account(self):
        acct = MagicMock()
        acct.id = 1
        acct.aws_account_id = "123456789012"
        return acct

    def test_ec2_instance_service_and_category(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="i-abc",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            status="running",
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert row["service"] == "ec2"
        assert row["resource_metadata"]["resource_category"] == "compute"
        assert row["resource_metadata"]["billable"] is True

    def test_vpc_service_is_vpc_not_ec2(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="vpc-001",
            resource_type=ResourceType.VPC,
            region="us-east-1",
            status="available",
            extra={"is_default": True, "cidr_block": "172.31.0.0/16"},
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert row["service"] == "vpc", f"VPC service must be 'vpc', got '{row['service']}'"
        assert row["resource_metadata"]["resource_category"] == "networking"
        assert row["resource_metadata"]["billable"] is False

    def test_subnet_service_is_vpc_not_ec2(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="subnet-001",
            resource_type=ResourceType.SUBNET,
            region="us-east-1",
            status="available",
            extra={"is_default": True},
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert row["service"] == "vpc"
        assert row["resource_metadata"]["billable"] is False

    def test_security_group_service_is_security_group_not_ec2(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="sg-001",
            resource_type=ResourceType.SECURITY_GROUP,
            region="us-east-1",
            status="active",
            extra={"group_name": "default", "is_default": True},
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert (
            row["service"] == "security-group"
        ), f"SecurityGroup service must be 'security-group', got '{row['service']}'"
        assert row["resource_metadata"]["billable"] is False

    def test_elastic_ip_service_is_networking_not_ec2(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="eipalloc-001",
            resource_type=ResourceType.ELASTIC_IP,
            region="us-east-1",
            status="unassociated",
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert row["service"] == "networking"
        assert row["resource_metadata"]["billable"] is True  # unassociated EIPs cost money

    def test_nat_gateway_service_is_networking_not_ec2(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="nat-001",
            resource_type=ResourceType.NAT_GATEWAY,
            region="us-east-1",
            status="available",
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert row["service"] == "networking"
        assert row["resource_metadata"]["resource_category"] == "networking"

    def test_ebs_service_and_category(self):
        account = self._make_account()
        res = InventoryResource(
            resource_id="vol-001",
            resource_type=ResourceType.EBS_VOLUME,
            region="us-east-1",
            status="available",
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        assert row["service"] == "ebs"
        assert row["resource_metadata"]["resource_category"] == "storage"
        assert row["resource_metadata"]["billable"] is True

    def test_collector_extra_overrides_injected_category(self):
        """A collector can override resource_category via extra if needed."""
        account = self._make_account()
        res = InventoryResource(
            resource_id="i-override",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            status="running",
            extra={"resource_category": "custom-override"},
        )
        row = InventoryService._resource_to_row(account, res, _NOW)
        # setdefault means collector value wins
        assert row["resource_metadata"]["resource_category"] == "custom-override"


# ---------------------------------------------------------------------------
# 4. is_default metadata from collectors
# ---------------------------------------------------------------------------


class TestIsDefaultMetadata:
    """VPCCollector / SubnetCollector / SecurityGroupCollector must expose is_default."""

    def test_vpc_collector_exposes_is_default_true(self):
        from app.integrations.aws.collectors.vpc import VPCCollector
        from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

        factory = MagicMock()
        collector = VPCCollector(
            factory,
            assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123:role/R"),
            session_config=AWSSessionConfig(region_name="us-east-1"),
        )
        mock_client = MagicMock()
        mock_pag = MagicMock()
        mock_client.get_paginator.return_value = mock_pag
        mock_pag.paginate.return_value = [
            {
                "Vpcs": [
                    {
                        "VpcId": "vpc-default",
                        "State": "available",
                        "IsDefault": True,
                        "CidrBlock": "172.31.0.0/16",
                        "Tags": [],
                        "DhcpOptionsId": "dopt-1",
                        "InstanceTenancy": "default",
                        "Ipv6CidrBlockAssociationSet": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert resources[0].extra["is_default"] is True

    def test_vpc_collector_exposes_is_default_false(self):
        from app.integrations.aws.collectors.vpc import VPCCollector
        from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

        factory = MagicMock()
        collector = VPCCollector(
            factory,
            assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123:role/R"),
            session_config=AWSSessionConfig(region_name="us-east-1"),
        )
        mock_client = MagicMock()
        mock_pag = MagicMock()
        mock_client.get_paginator.return_value = mock_pag
        mock_pag.paginate.return_value = [
            {
                "Vpcs": [
                    {
                        "VpcId": "vpc-custom",
                        "State": "available",
                        "IsDefault": False,
                        "CidrBlock": "10.0.0.0/16",
                        "Tags": [],
                        "DhcpOptionsId": "dopt-1",
                        "InstanceTenancy": "default",
                        "Ipv6CidrBlockAssociationSet": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert resources[0].extra["is_default"] is False

    def test_subnet_collector_exposes_is_default_for_az(self):
        from app.integrations.aws.collectors.vpc import SubnetCollector
        from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

        factory = MagicMock()
        collector = SubnetCollector(
            factory,
            assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123:role/R"),
            session_config=AWSSessionConfig(region_name="us-east-1"),
        )
        mock_client = MagicMock()
        mock_pag = MagicMock()
        mock_client.get_paginator.return_value = mock_pag
        mock_pag.paginate.return_value = [
            {
                "Subnets": [
                    {
                        "SubnetId": "subnet-default",
                        "State": "available",
                        "Tags": [],
                        "DefaultForAz": True,
                        "VpcId": "vpc-default",
                        "CidrBlock": "172.31.0.0/20",
                        "AvailabilityZone": "us-east-1a",
                        "AvailableIpAddressCount": 4089,
                        "MapPublicIpOnLaunch": True,
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        r = resources[0]
        assert r.extra["is_default"] is True
        assert r.extra["default_for_az"] is True

    def test_security_group_default_is_flagged(self):
        from app.integrations.aws.collectors.vpc import SecurityGroupCollector
        from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

        factory = MagicMock()
        collector = SecurityGroupCollector(
            factory,
            assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123:role/R"),
            session_config=AWSSessionConfig(region_name="us-east-1"),
        )
        mock_client = MagicMock()
        mock_pag = MagicMock()
        mock_client.get_paginator.return_value = mock_pag
        mock_pag.paginate.return_value = [
            {
                "SecurityGroups": [
                    {
                        "GroupId": "sg-default",
                        "GroupName": "default",
                        "Description": "default VPC security group",
                        "VpcId": "vpc-default",
                        "Tags": [],
                        "IpPermissions": [],
                        "IpPermissionsEgress": [],
                    },
                    {
                        "GroupId": "sg-custom",
                        "GroupName": "my-sg",
                        "Description": "Custom sg",
                        "VpcId": "vpc-default",
                        "Tags": [],
                        "IpPermissions": [{"IpProtocol": "tcp"}],
                        "IpPermissionsEgress": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        default_sg = next(r for r in resources if r.resource_id == "sg-default")
        custom_sg = next(r for r in resources if r.resource_id == "sg-custom")

        assert default_sg.extra["is_default"] is True, "default SG must have is_default=True"
        assert custom_sg.extra["is_default"] is False, "custom SG must have is_default=False"

    def test_default_resources_remain_in_inventory(self):
        """Default VPC/Subnet/SG must NOT be filtered from inventory results."""
        from app.integrations.aws.collectors.vpc import SecurityGroupCollector
        from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

        factory = MagicMock()
        collector = SecurityGroupCollector(
            factory,
            assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123:role/R"),
            session_config=AWSSessionConfig(region_name="us-east-1"),
        )
        mock_client = MagicMock()
        mock_pag = MagicMock()
        mock_client.get_paginator.return_value = mock_pag
        mock_pag.paginate.return_value = [
            {
                "SecurityGroups": [
                    {
                        "GroupId": "sg-default",
                        "GroupName": "default",
                        "Description": "default VPC security group",
                        "VpcId": "vpc-default",
                        "Tags": [],
                        "IpPermissions": [],
                        "IpPermissionsEgress": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        # The default SG must still be in the list — not hidden
        assert len(resources) == 1, "Default security group must appear in inventory results"
        assert resources[0].resource_id == "sg-default"
        assert resources[0].extra["is_default"] is True


# ---------------------------------------------------------------------------
# 5. End-to-end: inventory_service._resource_to_row for networking types
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sync_inventory_maps_vpc_resources_to_correct_service():
    """
    When the runner returns VPC/SG/Subnet resources, the service field in the
    upserted rows must reflect the correct semantic service (vpc, security-group)
    and NOT 'ec2'.
    """
    session = AsyncMock()
    service = InventoryService(session)

    user = MagicMock()
    user.id = 1

    account = MagicMock()
    account.id = 42
    account.aws_account_id = "123456789012"
    account.role_arn = "arn:aws:iam::123456789012:role/Role"
    account.default_region = "us-east-1"
    account.is_active = True

    service.aws_accounts_repo.get_by_id_for_user = AsyncMock(return_value=account)
    service.cloud_resource_repo.get_existing_keys = AsyncMock(return_value=set())
    service.cloud_resource_repo.bulk_upsert_raw = AsyncMock(return_value=3)
    service.cloud_resource_repo.delete_stale = AsyncMock(return_value=0)

    resources = [
        InventoryResource(
            resource_id="i-ec2",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
            status="running",
        ),
        InventoryResource(
            resource_id="vpc-001",
            resource_type=ResourceType.VPC,
            region="us-east-1",
            status="available",
            extra={"is_default": True},
        ),
        InventoryResource(
            resource_id="sg-default",
            resource_type=ResourceType.SECURITY_GROUP,
            region="us-east-1",
            status="active",
            extra={"group_name": "default", "is_default": True},
        ),
        InventoryResource(
            resource_id="subnet-001",
            resource_type=ResourceType.SUBNET,
            region="us-east-1",
            status="available",
            extra={"is_default": True},
        ),
        InventoryResource(
            resource_id="eipalloc-001",
            resource_type=ResourceType.ELASTIC_IP,
            region="us-east-1",
            status="unassociated",
        ),
        InventoryResource(
            resource_id="nat-001",
            resource_type=ResourceType.NAT_GATEWAY,
            region="us-east-1",
            status="available",
        ),
    ]

    mock_result = InventoryCollectionResult(
        resources=resources,
        errors=[],
        regions_scanned=["us-east-1"],
        default_region="us-east-1",
        successful_regions_by_type={
            rt.value: ["us-east-1"]
            for rt in [
                ResourceType.EC2_INSTANCE,
                ResourceType.VPC,
                ResourceType.SECURITY_GROUP,
                ResourceType.SUBNET,
                ResourceType.ELASTIC_IP,
                ResourceType.NAT_GATEWAY,
            ]
        },
    )

    with patch(
        "app.services.inventory_service.collect_account_inventory",
        return_value=mock_result,
    ):
        await service.sync_inventory(user, 42)

    upserted_rows = service.cloud_resource_repo.bulk_upsert_raw.call_args[0][0]
    rows_by_id = {r["resource_id"]: r for r in upserted_rows}

    # EC2 instance → service must be 'ec2'
    assert rows_by_id["i-ec2"]["service"] == "ec2", "EC2 instance must have service='ec2'"

    # VPC → must NOT be 'ec2'
    assert (
        rows_by_id["vpc-001"]["service"] == "vpc"
    ), f"VPC must have service='vpc', got '{rows_by_id['vpc-001']['service']}'"

    # Security Group → must NOT be 'ec2'
    assert rows_by_id["sg-default"]["service"] == "security-group", (
        f"SecurityGroup must have service='security-group', "
        f"got '{rows_by_id['sg-default']['service']}'"
    )

    # Subnet → must NOT be 'ec2'
    assert rows_by_id["subnet-001"]["service"] == "vpc"

    # EIP → must NOT be 'ec2'
    assert rows_by_id["eipalloc-001"]["service"] == "networking"

    # NAT Gateway → must NOT be 'ec2'
    assert rows_by_id["nat-001"]["service"] == "networking"

    # Default resources must all be present (not filtered out)
    assert "vpc-001" in rows_by_id, "Default VPC must appear in inventory"
    assert "sg-default" in rows_by_id, "Default SG must appear in inventory"
    assert "subnet-001" in rows_by_id, "Default subnet must appear in inventory"

    # Metadata classification
    vpc_meta = rows_by_id["vpc-001"]["resource_metadata"]
    assert vpc_meta["resource_category"] == "networking"
    assert vpc_meta["billable"] is False
    assert vpc_meta["is_default"] is True

    sg_meta = rows_by_id["sg-default"]["resource_metadata"]
    assert sg_meta["billable"] is False
    assert sg_meta["is_default"] is True

    ec2_meta = rows_by_id["i-ec2"]["resource_metadata"]
    assert ec2_meta["resource_category"] == "compute"
    assert ec2_meta["billable"] is True
