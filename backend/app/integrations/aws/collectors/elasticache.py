"""
ElastiCache cluster collector.

Discovers ElastiCache replication groups (Redis) and cache clusters (Memcached).
Replication groups are the modern construct for Redis; individual cache clusters
are used for Memcached and as the members of replication groups.
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class ElastiCacheClusterCollector(BaseCollector):
    service_name = "elasticache"
    resource_type = ResourceType.ELASTICACHE_CLUSTER

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)

            # --- Replication Groups (Redis) ---
            try:
                groups = self._paginate(
                    client, "describe_replication_groups", "ReplicationGroups"
                )
                for group in groups:
                    group_id = group["ReplicationGroupId"]
                    # Tags require ARN; skip non-fatally if unavailable
                    tags = {}
                    try:
                        arn = group.get("ARN") or ""
                        if arn:
                            resp = client.list_tags_for_resource(ResourceName=arn)
                            tags = self._tags_to_dict(resp.get("TagList"))
                    except Exception:
                        pass
                    resources.append(
                        InventoryResource(
                            resource_id=group_id,
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags) or group.get("Description") or group_id,
                            region=region,
                            status=group.get("Status"),
                            arn=group.get("ARN"),
                            tags=tags,
                            extra={
                                "engine": "redis",
                                "node_count": len(group.get("MemberClusters", [])),
                                "automatic_failover": group.get("AutomaticFailover"),
                                "multi_az": group.get("MultiAZ"),
                                "primary_endpoint": (
                                    group.get("NodeGroups", [{}])[0]
                                    .get("PrimaryEndpoint", {})
                                    .get("Address")
                                    if group.get("NodeGroups")
                                    else None
                                ),
                                "at_rest_encryption": group.get("AtRestEncryptionEnabled"),
                                "transit_encryption": group.get("TransitEncryptionEnabled"),
                            },
                        )
                    )
            except Exception as exc:
                logger.warning(
                    "ElastiCache replication groups unavailable in %s: %s", region, exc
                )

            # --- Cache Clusters (Memcached and orphaned Redis clusters) ---
            try:
                clusters = self._paginate(
                    client, "describe_cache_clusters", "CacheClusters"
                )
                for cluster in clusters:
                    # Skip Redis clusters that belong to a replication group —
                    # they are already represented by the group.
                    if cluster.get("ReplicationGroupId"):
                        continue
                    cluster_id = cluster["CacheClusterId"]
                    tags = {}
                    try:
                        arn = cluster.get("ARN") or ""
                        if arn:
                            resp = client.list_tags_for_resource(ResourceName=arn)
                            tags = self._tags_to_dict(resp.get("TagList"))
                    except Exception:
                        pass
                    resources.append(
                        InventoryResource(
                            resource_id=cluster_id,
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags) or cluster_id,
                            region=region,
                            status=cluster.get("CacheClusterStatus"),
                            arn=cluster.get("ARN"),
                            tags=tags,
                            created_at=cluster.get("CacheClusterCreateTime"),
                            extra={
                                "engine": cluster.get("Engine"),
                                "engine_version": cluster.get("EngineVersion"),
                                "node_type": cluster.get("CacheNodeType"),
                                "num_cache_nodes": cluster.get("NumCacheNodes"),
                                "availability_zone": cluster.get("PreferredAvailabilityZone"),
                            },
                        )
                    )
            except Exception as exc:
                logger.warning(
                    "ElastiCache cache clusters unavailable in %s: %s", region, exc
                )

        except Exception as exc:
            logger.error("ElastiCache collector failed in %s: %s", region, exc)
            raise
        return resources
