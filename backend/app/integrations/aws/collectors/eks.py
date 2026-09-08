"""
Amazon EKS cluster collector.

list_clusters returns only names; describe_cluster provides status, ARN,
Kubernetes version, and other details.
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class EKSClusterCollector(BaseCollector):
    service_name = "eks"
    resource_type = ResourceType.EKS_CLUSTER

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)

            cluster_names: List[str] = []
            paginator = client.get_paginator("list_clusters")
            for page in paginator.paginate():
                cluster_names.extend(page.get("clusters", []))

            logger.info(
                "EKS list_clusters returned %d cluster(s) in %s",
                len(cluster_names),
                region,
            )

            for name in cluster_names:
                try:
                    resp = client.describe_cluster(name=name)
                    cluster = resp.get("cluster", {})
                    tags = cluster.get("tags") or {}
                    resources.append(
                        InventoryResource(
                            resource_id=name,
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags) or name,
                            region=region,
                            status=cluster.get("status"),
                            arn=cluster.get("arn"),
                            tags=tags,
                            created_at=cluster.get("createdAt"),
                            extra={
                                "kubernetes_version": cluster.get("version"),
                                "platform_version": cluster.get("platformVersion"),
                                "role_arn": cluster.get("roleArn"),
                                "endpoint": cluster.get("endpoint"),
                                "logging_enabled": bool(
                                    cluster.get("logging", {})
                                    .get("clusterLogging", [])
                                ),
                            },
                        )
                    )
                except Exception as exc:
                    logger.error(
                        "EKS describe_cluster failed for %s in %s: %s", name, region, exc
                    )

        except Exception as exc:
            logger.error("EKS collector failed in %s: %s", region, exc)
            raise
        return resources
