"""
Aurora / RDS Cluster collector.

Discovers RDS DB Clusters (Aurora MySQL, Aurora PostgreSQL, Aurora Serverless v2,
Multi-AZ DB Clusters). These are distinct from RDS Instances and are only returned
by describe_db_clusters, NOT describe_db_instances.
"""

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class RDSClusterCollector(BaseCollector):
    service_name = "rds"
    resource_type = ResourceType.RDS_CLUSTER

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            clusters = self._paginate(client, "describe_db_clusters", "DBClusters")
            for cluster in clusters:
                tags = self._tags_to_dict(cluster.get("TagList"))
                cluster_id = cluster["DBClusterIdentifier"]
                resources.append(
                    InventoryResource(
                        resource_id=cluster_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or cluster_id,
                        region=region,
                        status=cluster.get("Status"),
                        arn=cluster.get("DBClusterArn"),
                        tags=tags,
                        created_at=cluster.get("ClusterCreateTime"),
                        extra={
                            "engine": cluster.get("Engine"),
                            "engine_version": cluster.get("EngineVersion"),
                            "engine_mode": cluster.get("EngineMode"),
                            "instance_count": len(cluster.get("DBClusterMembers", [])),
                            "multi_az": cluster.get("MultiAZ"),
                            "availability_zones": cluster.get("AvailabilityZones", []),
                            "endpoint": cluster.get("Endpoint"),
                            "reader_endpoint": cluster.get("ReaderEndpoint"),
                            "port": cluster.get("Port"),
                            "storage_encrypted": cluster.get("StorageEncrypted"),
                            "deletion_protection": cluster.get("DeletionProtection"),
                            "serverless_v2_scaling": cluster.get(
                                "ServerlessV2ScalingConfiguration"
                            ),
                        },
                    )
                )
        except Exception as exc:
            logger.error("RDSCluster collector failed in %s: %s", region, exc)
            raise
        return resources
