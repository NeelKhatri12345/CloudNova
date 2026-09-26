"""
VPC, Subnet, and Security Group collectors.

All three use the EC2 API and share a single module since they are all
fundamental networking constructs discovered together.
"""

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class VPCCollector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.VPC

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            vpcs = self._paginate(client, "describe_vpcs", "Vpcs")
            for vpc in vpcs:
                tags = self._tags_to_dict(vpc.get("Tags"))
                vpc_id = vpc["VpcId"]
                is_default = bool(vpc.get("IsDefault", False))
                resources.append(
                    InventoryResource(
                        resource_id=vpc_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or vpc_id,
                        region=region,
                        status=vpc.get("State"),
                        tags=tags,
                        extra={
                            "cidr_block": vpc.get("CidrBlock"),
                            "is_default": is_default,
                            "is_aws_managed": is_default,
                            "dhcp_options_id": vpc.get("DhcpOptionsId"),
                            "instance_tenancy": vpc.get("InstanceTenancy"),
                            "ipv6_cidr_blocks": [
                                a.get("Ipv6CidrBlock")
                                for a in vpc.get("Ipv6CidrBlockAssociationSet", [])
                            ],
                        },
                    )
                )
        except Exception as exc:
            logger.error("VPC collector failed in %s: %s", region, exc)
            raise
        return resources


class SubnetCollector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.SUBNET

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            subnets = self._paginate(client, "describe_subnets", "Subnets")
            for subnet in subnets:
                tags = self._tags_to_dict(subnet.get("Tags"))
                subnet_id = subnet["SubnetId"]
                is_default = bool(subnet.get("DefaultForAz", False))
                resources.append(
                    InventoryResource(
                        resource_id=subnet_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or subnet_id,
                        region=region,
                        status=subnet.get("State"),
                        tags=tags,
                        extra={
                            "vpc_id": subnet.get("VpcId"),
                            "cidr_block": subnet.get("CidrBlock"),
                            "availability_zone": subnet.get("AvailabilityZone"),
                            "available_ip_count": subnet.get("AvailableIpAddressCount"),
                            "default_for_az": subnet.get("DefaultForAz"),
                            "is_default": is_default,
                            "is_aws_managed": is_default,
                            "map_public_ip": subnet.get("MapPublicIpOnLaunch"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("Subnet collector failed in %s: %s", region, exc)
            raise
        return resources


class SecurityGroupCollector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.SECURITY_GROUP

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            groups = self._paginate(client, "describe_security_groups", "SecurityGroups")
            for sg in groups:
                tags = self._tags_to_dict(sg.get("Tags"))
                sg_id = sg["GroupId"]
                # The default security group created automatically by AWS for every VPC is named
                # "default"
                is_default = sg.get("GroupName") == "default"
                resources.append(
                    InventoryResource(
                        resource_id=sg_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or sg.get("GroupName") or sg_id,
                        region=region,
                        status="active",
                        tags=tags,
                        extra={
                            "group_name": sg.get("GroupName"),
                            "description": sg.get("Description"),
                            "vpc_id": sg.get("VpcId"),
                            "inbound_rule_count": len(sg.get("IpPermissions", [])),
                            "outbound_rule_count": len(sg.get("IpPermissionsEgress", [])),
                            "is_default": is_default,
                            "is_aws_managed": is_default,
                        },
                    )
                )
        except Exception as exc:
            logger.error("SecurityGroup collector failed in %s: %s", region, exc)
            raise
        return resources
