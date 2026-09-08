"""
EBS volume collector.
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class EBSCollector(BaseCollector):
    service_name = "ec2"  # EBS calls go through the EC2 API
    resource_type = ResourceType.EBS_VOLUME

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            volumes = self._paginate(
                client, "describe_volumes", "Volumes",
            )
            for vol in volumes:
                tags = self._tags_to_dict(vol.get("Tags"))
                attachments = vol.get("Attachments", [])
                volume_id = vol["VolumeId"]
                resources.append(
                    InventoryResource(
                        resource_id=volume_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags),
                        region=region,
                        status=vol.get("State"),
                        # EBS DescribeVolumes does not return ARNs; leave None.
                        arn=None,
                        tags=tags,
                        created_at=vol.get("CreateTime"),
                        extra={
                            "size_gb": vol.get("Size"),
                            "volume_type": vol.get("VolumeType"),
                            "iops": vol.get("Iops"),
                            "throughput_mbps": vol.get("Throughput"),
                            "encrypted": vol.get("Encrypted"),
                            "availability_zone": vol.get("AvailabilityZone"),
                            "snapshot_id": vol.get("SnapshotId"),
                            "attached_to": (
                                attachments[0].get("InstanceId")
                                if attachments
                                else None
                            ),
                            "attachment_state": (
                                attachments[0].get("State")
                                if attachments
                                else None
                            ),
                        },
                    )
                )
        except Exception as exc:
            logger.error("EBS collector failed in %s: %s", region, exc)
            raise
        return resources
