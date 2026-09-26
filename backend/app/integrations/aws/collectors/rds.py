"""
RDS instance collector.
"""

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class RDSCollector(BaseCollector):
    service_name = "rds"
    resource_type = ResourceType.RDS_INSTANCE

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            instances = self._paginate(
                client,
                "describe_db_instances",
                "DBInstances",
            )
            for db in instances:
                # RDS tags come from ARN-based list_tags_for_resource;
                # the describe response includes TagList since 2018.
                tags = self._tags_to_dict(db.get("TagList"))
                resources.append(
                    InventoryResource(
                        resource_id=db["DBInstanceIdentifier"],
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or db.get("DBInstanceIdentifier"),
                        region=region,
                        status=db.get("DBInstanceStatus"),
                        arn=db.get("DBInstanceArn"),
                        tags=tags,
                        created_at=db.get("InstanceCreateTime"),
                        extra={
                            "engine": db.get("Engine"),
                            "engine_version": db.get("EngineVersion"),
                            "instance_class": db.get("DBInstanceClass"),
                            "storage_gb": db.get("AllocatedStorage"),
                            "multi_az": db.get("MultiAZ"),
                            "availability_zone": db.get("AvailabilityZone"),
                            "vpc_id": db.get("DBSubnetGroup", {}).get("VpcId"),
                            "endpoint": db.get("Endpoint", {}).get("Address"),
                            "port": db.get("Endpoint", {}).get("Port"),
                            "storage_type": db.get("StorageType"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("RDS collector failed in %s: %s", region, exc)
            raise
        return resources
