"""
Networking collectors: Elastic IPs, NAT Gateways, and Load Balancers (ALB/NLB).

- ElasticIPCollector      uses ec2:describe_addresses
- NatGatewayCollector     uses ec2:describe_nat_gateways
- LoadBalancerCollector   uses elbv2:describe_load_balancers (ALB + NLB)
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class ElasticIPCollector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.ELASTIC_IP

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            # describe_addresses does not support pagination (returns all at once)
            resp = client.describe_addresses()
            addresses = resp.get("Addresses", [])
            logger.info(
                "EC2 describe_addresses returned %d EIP(s) in %s",
                len(addresses),
                region,
            )
            for addr in addresses:
                tags = self._tags_to_dict(addr.get("Tags"))
                alloc_id = addr.get("AllocationId") or addr.get("PublicIp", "")
                status = "associated" if addr.get("AssociationId") else "unassociated"
                resources.append(
                    InventoryResource(
                        resource_id=alloc_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or addr.get("PublicIp") or alloc_id,
                        region=region,
                        status=status,
                        tags=tags,
                        extra={
                            "public_ip": addr.get("PublicIp"),
                            "private_ip": addr.get("PrivateIpAddress"),
                            "instance_id": addr.get("InstanceId"),
                            "network_interface_id": addr.get("NetworkInterfaceId"),
                            "domain": addr.get("Domain"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("ElasticIP collector failed in %s: %s", region, exc)
            raise
        return resources


class NatGatewayCollector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.NAT_GATEWAY

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            gateways = self._paginate(client, "describe_nat_gateways", "NatGateways")
            for gw in gateways:
                tags = self._tags_to_dict(gw.get("Tags"))
                gw_id = gw["NatGatewayId"]
                resources.append(
                    InventoryResource(
                        resource_id=gw_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or gw_id,
                        region=region,
                        status=gw.get("State"),
                        tags=tags,
                        created_at=gw.get("CreateTime"),
                        extra={
                            "vpc_id": gw.get("VpcId"),
                            "subnet_id": gw.get("SubnetId"),
                            "connectivity_type": gw.get("ConnectivityType"),
                            "public_ip": (
                                gw.get("NatGatewayAddresses", [{}])[0].get("PublicIp")
                                if gw.get("NatGatewayAddresses")
                                else None
                            ),
                        },
                    )
                )
        except Exception as exc:
            logger.error("NatGateway collector failed in %s: %s", region, exc)
            raise
        return resources


class LoadBalancerCollector(BaseCollector):
    """Collects ALB and NLB resources via ELBv2 API."""

    service_name = "elbv2"
    resource_type = ResourceType.LOAD_BALANCER

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            lbs = self._paginate(client, "describe_load_balancers", "LoadBalancers")
            logger.info(
                "ELBv2 describe_load_balancers returned %d LB(s) in %s",
                len(lbs),
                region,
            )
            for lb in lbs:
                arn = lb.get("LoadBalancerArn", "")
                tags = self._get_lb_tags(client, arn)
                lb_name = lb.get("LoadBalancerName", "")
                resources.append(
                    InventoryResource(
                        resource_id=arn or lb_name,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or lb_name,
                        region=region,
                        status=lb.get("State", {}).get("Code"),
                        arn=arn,
                        tags=tags,
                        created_at=lb.get("CreatedTime"),
                        extra={
                            "type": lb.get("Type"),
                            "scheme": lb.get("Scheme"),
                            "dns_name": lb.get("DNSName"),
                            "vpc_id": lb.get("VpcId"),
                            "ip_address_type": lb.get("IpAddressType"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("LoadBalancer collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_lb_tags(client, arn: str) -> dict:
        if not arn:
            return {}
        try:
            resp = client.describe_tags(ResourceArns=[arn])
            tag_descs = resp.get("TagDescriptions", [])
            if tag_descs:
                return {t["Key"]: t["Value"] for t in tag_descs[0].get("Tags", [])}
        except Exception:
            pass
        return {}
