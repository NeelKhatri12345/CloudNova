"""
Unit tests for default AWS resource identification and filtering.

Verifies:
  1. Default VPC, default subnet, and default security group are marked
     is_default=True and is_aws_managed=True.
  2. Custom VPC, subnet, security group, and EC2/EBS/RDS/Lambda/S3 are is_default=False.
  3. GET /inventory (include_default=False) excludes default resources by default.
  4. GET /inventory (include_default=True) includes default resources.
  5. hidden_default_count and total counts are calculated accurately.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.aws_account import AWSAccount
from app.models.cloud_resource import CloudResource
from app.models.user import User
from app.services.inventory_service import InventoryService
from app.integrations.aws.collectors.vpc import (
    VPCCollector,
    SubnetCollector,
    SecurityGroupCollector,
)
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

_NOW = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 1. Collector-level detection tests
# ---------------------------------------------------------------------------


class TestDefaultResourceDetection:
    """Verify that collectors accurately set is_default and is_aws_managed based on AWS metadata."""

    def test_default_vpc_detected(self):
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
                    },
                    {
                        "VpcId": "vpc-custom",
                        "State": "available",
                        "IsDefault": False,
                        "CidrBlock": "10.0.0.0/16",
                        "Tags": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        default_vpc = next(r for r in resources if r.resource_id == "vpc-default")
        custom_vpc = next(r for r in resources if r.resource_id == "vpc-custom")

        assert default_vpc.extra["is_default"] is True
        assert default_vpc.extra["is_aws_managed"] is True
        assert custom_vpc.extra["is_default"] is False
        assert custom_vpc.extra["is_aws_managed"] is False

    def test_default_subnet_detected(self):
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
                        "SubnetId": "subnet-def",
                        "State": "available",
                        "DefaultForAz": True,
                        "Tags": [],
                    },
                    {
                        "SubnetId": "subnet-cust",
                        "State": "available",
                        "DefaultForAz": False,
                        "Tags": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        def_sub = next(r for r in resources if r.resource_id == "subnet-def")
        cust_sub = next(r for r in resources if r.resource_id == "subnet-cust")

        assert def_sub.extra["is_default"] is True
        assert def_sub.extra["is_aws_managed"] is True
        assert cust_sub.extra["is_default"] is False
        assert cust_sub.extra["is_aws_managed"] is False

    def test_default_security_group_detected(self):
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
                    {"GroupId": "sg-def", "GroupName": "default", "VpcId": "vpc-1", "Tags": []},
                    {"GroupId": "sg-cust", "GroupName": "my-web-sg", "VpcId": "vpc-1", "Tags": []},
                    {
                        "GroupId": "sg-custom-default-name",
                        "GroupName": "default-app-sg",
                        "VpcId": "vpc-1",
                        "Tags": [],
                    },
                ]
            }
        ]
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        def_sg = next(r for r in resources if r.resource_id == "sg-def")
        cust_sg = next(r for r in resources if r.resource_id == "sg-cust")
        custom_name_sg = next(r for r in resources if r.resource_id == "sg-custom-default-name")

        # GroupName == "default" is the AWS default SG
        assert def_sg.extra["is_default"] is True
        assert def_sg.extra["is_aws_managed"] is True

        # Custom SGs (even if name contains "default") are NOT marked default
        assert cust_sg.extra["is_default"] is False
        assert custom_name_sg.extra["is_default"] is False


# ---------------------------------------------------------------------------
# 2. Service-level filtering tests (include_default=False vs True)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_grouped_inventory_resource_scopes():
    session = AsyncMock()
    service = InventoryService(session)

    user = MagicMock(spec=User)
    user.id = 1

    account = MagicMock(spec=AWSAccount)
    account.id = 10
    account.aws_account_id = "123456789012"

    service.aws_accounts_repo.list_by_user_id = AsyncMock(return_value=[account])

    # Create mock DB objects
    res_ec2 = CloudResource(
        id=1,
        aws_account_db_id=10,
        aws_account_id="123456789012",
        resource_id="i-1",
        resource_type="ec2:instance",
        service="ec2",
        region="us-east-1",
        name="web",
        status="running",
        tags={},
        resource_metadata={"is_default": False, "resource_category": "compute"},
        discovered_at=_NOW,
        updated_at=_NOW,
    )
    res_default_vpc = CloudResource(
        id=2,
        aws_account_db_id=10,
        aws_account_id="123456789012",
        resource_id="vpc-default",
        resource_type="ec2:vpc",
        service="vpc",
        region="us-east-1",
        name="vpc-default",
        status="available",
        tags={},
        resource_metadata={"is_default": True, "is_aws_managed": True},
        discovered_at=_NOW,
        updated_at=_NOW,
    )
    res_custom_vpc = CloudResource(
        id=3,
        aws_account_db_id=10,
        aws_account_id="123456789012",
        resource_id="vpc-custom",
        resource_type="ec2:vpc",
        service="vpc",
        region="us-east-1",
        name="vpc-custom",
        status="available",
        tags={},
        resource_metadata={"is_default": False},
        discovered_at=_NOW,
        updated_at=_NOW,
    )
    res_default_sg = CloudResource(
        id=4,
        aws_account_db_id=10,
        aws_account_id="123456789012",
        resource_id="sg-default",
        resource_type="ec2:security-group",
        service="security-group",
        region="us-east-1",
        name="default",
        status="active",
        tags={},
        resource_metadata={"is_default": True, "is_aws_managed": True},
        discovered_at=_NOW,
        updated_at=_NOW,
    )

    service.cloud_resource_repo.list_by_user_accounts = AsyncMock(
        return_value=[res_ec2, res_default_vpc, res_custom_vpc, res_default_sg]
    )

    # 1) scope='user' (default behavior): returns only user resources
    resp_user = await service.get_grouped_inventory(user, scope="user")
    assert resp_user.total == 2  # i-1 and vpc-custom
    assert resp_user.hidden_default_count == 2
    user_ids = [r.resource_id for sg in resp_user.services for r in sg.resources]
    assert "i-1" in user_ids
    assert "vpc-custom" in user_ids
    assert "vpc-default" not in user_ids
    assert "sg-default" not in user_ids

    # 2) scope='default': returns ONLY default resources
    resp_default = await service.get_grouped_inventory(user, scope="default")
    assert resp_default.total == 2  # vpc-default and sg-default
    assert resp_default.hidden_default_count == 2
    default_ids = [r.resource_id for sg in resp_default.services for r in sg.resources]
    assert "vpc-default" in default_ids
    assert "sg-default" in default_ids
    assert "i-1" not in default_ids
    assert "vpc-custom" not in default_ids

    # 3) scope='all': returns both user and default resources
    resp_all = await service.get_grouped_inventory(user, scope="all")
    assert resp_all.total == 4  # all 4 resources
    assert resp_all.hidden_default_count == 2
    all_ids = [r.resource_id for sg in resp_all.services for r in sg.resources]
    assert "i-1" in all_ids
    assert "vpc-custom" in all_ids
    assert "vpc-default" in all_ids
    assert "sg-default" in all_ids

    # 4) Legacy include_default=True fallback
    resp_legacy = await service.get_grouped_inventory(user, include_default=True)
    assert resp_legacy.total == 4
