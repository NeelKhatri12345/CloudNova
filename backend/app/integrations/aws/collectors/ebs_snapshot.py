"""
EBS Snapshot collector.

Collects user-owned snapshots using ec2:DescribeSnapshots with OwnerIds=['self'].
Does NOT collect public/AWS-managed snapshots.
"""

from __future__ import annotations

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class EBSSnapshotCollector(BaseCollector):
    service_name = "ec2"
    resource_type = ResourceType.EBS_SNAPSHOT

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            snapshots = self._paginate(
                client,
                "describe_snapshots",
                "Snapshots",
                OwnerIds=["self"],
            )
            logger.info(
                "EC2 describe_snapshots returned %d snapshot(s) in %s",
                len(snapshots),
                region,
            )
            for snap in snapshots:
                tags = self._tags_to_dict(snap.get("Tags"))
                snap_id = snap["SnapshotId"]
                resources.append(
                    InventoryResource(
                        resource_id=snap_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or snap.get("Description") or snap_id,
                        region=region,
                        status=snap.get("State"),
                        arn=None,  # Snapshots don't have simple ARNs
                        tags=tags,
                        created_at=snap.get("StartTime"),
                        extra={
                            "volume_id": snap.get("VolumeId"),
                            "volume_size_gb": snap.get("VolumeSize"),
                            "description": snap.get("Description"),
                            "encrypted": snap.get("Encrypted"),
                            "progress": snap.get("Progress"),
                            "owner_id": snap.get("OwnerId"),
                            # start_time persists the actual AWS snapshot creation
                            # timestamp through inventory_service._resource_to_row()
                            # into resource_metadata, so the optimization rule can
                            # compute accurate snapshot age (discovered_at is always
                            # the last sync time, not the original creation date).
                            "start_time": (
                                snap.get("StartTime").isoformat()
                                if snap.get("StartTime")
                                and hasattr(snap.get("StartTime"), "isoformat")
                                else (str(snap.get("StartTime")) if snap.get("StartTime") else None)
                            ),
                        },
                    )
                )
        except Exception as exc:
            logger.error("EBSSnapshot collector failed in %s: %s", region, exc)
            raise
        return resources
