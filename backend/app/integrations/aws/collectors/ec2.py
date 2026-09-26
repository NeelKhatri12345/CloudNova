"""
EC2 instance collector.
"""

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class EC2Collector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.EC2_INSTANCE

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            reservations = self._paginate(
                client,
                "describe_instances",
                "Reservations",
            )
            for reservation in reservations:
                for inst in reservation.get("Instances", []):
                    tags = self._tags_to_dict(inst.get("Tags"))
                    # EC2 DescribeInstances does not return an ARN directly;
                    # construct it from the account ID embedded in the instance ID.
                    # The account ID is derived at the service layer from aws_account_id.
                    # Collect attached EBS volumes from BlockDeviceMappings.
                    # DescribeInstances returns these inline; no extra API call needed.
                    block_devices = inst.get("BlockDeviceMappings", [])
                    attached_volume_ids = [
                        bdm["Ebs"]["VolumeId"]
                        for bdm in block_devices
                        if bdm.get("Ebs", {}).get("VolumeId")
                    ]
                    resources.append(
                        InventoryResource(
                            resource_id=inst["InstanceId"],
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags),
                            region=region,
                            status=inst.get("State", {}).get("Name"),
                            tags=tags,
                            created_at=inst.get("LaunchTime"),
                            extra={
                                "instance_type": inst.get("InstanceType"),
                                "availability_zone": inst.get("Placement", {}).get(
                                    "AvailabilityZone"
                                ),
                                "private_ip": inst.get("PrivateIpAddress"),
                                "public_ip": inst.get("PublicIpAddress"),
                                "vpc_id": inst.get("VpcId"),
                                "subnet_id": inst.get("SubnetId"),
                                "platform": inst.get("PlatformDetails"),
                                "architecture": inst.get("Architecture"),
                                # EBS attachment evidence (required by Ec2StoppedWithEbsRule)
                                "attached_volume_count": len(attached_volume_ids),
                                "attached_volume_ids": attached_volume_ids,
                            },
                        )
                    )
        except Exception as exc:
            logger.error("EC2 collector failed in %s: %s", region, exc)
            raise
        return resources
