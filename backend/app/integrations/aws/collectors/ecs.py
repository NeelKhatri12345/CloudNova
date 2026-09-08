"""
ECS cluster and service collectors.

Two separate collector classes so they appear as distinct resource_types in the
inventory:

  ECSClusterCollector  → ecs:cluster
  ECSServiceCollector  → ecs:service  (iterates each cluster to list services)
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)

_DESCRIBE_BATCH = 100  # AWS maximum for describe_clusters / describe_services


class ECSClusterCollector(BaseCollector):
    service_name = "ecs"
    resource_type = ResourceType.ECS_CLUSTER

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)

            # list_clusters returns ARNs
            cluster_arns: List[str] = []
            paginator = client.get_paginator("list_clusters")
            for page in paginator.paginate():
                cluster_arns.extend(page.get("clusterArns", []))

            logger.info(
                "ECS list_clusters returned %d cluster(s) in %s",
                len(cluster_arns),
                region,
            )

            # describe_clusters accepts up to 100 ARNs
            for i in range(0, len(cluster_arns), _DESCRIBE_BATCH):
                batch = cluster_arns[i : i + _DESCRIBE_BATCH]
                try:
                    resp = client.describe_clusters(clusters=batch, include=["TAGS"])
                    for cluster in resp.get("clusters", []):
                        tags = self._tags_to_dict(
                            cluster.get("tags"), key_field="key", value_field="value"
                        )
                        cluster_name = cluster.get("clusterName", "")
                        arn = cluster.get("clusterArn", "")
                        resources.append(
                            InventoryResource(
                                resource_id=cluster_name or arn,
                                resource_type=self.resource_type,
                                name=self._name_from_tags(tags) or cluster_name,
                                region=region,
                                status=cluster.get("status"),
                                arn=arn,
                                tags=tags,
                                extra={
                                    "active_services_count": cluster.get("activeServicesCount"),
                                    "running_tasks_count": cluster.get("runningTasksCount"),
                                    "pending_tasks_count": cluster.get("pendingTasksCount"),
                                    "registered_container_instances_count": cluster.get(
                                        "registeredContainerInstancesCount"
                                    ),
                                },
                            )
                        )
                except Exception as exc:
                    logger.error(
                        "ECS describe_clusters batch failed in %s: %s", region, exc
                    )

        except Exception as exc:
            logger.error("ECS cluster collector failed in %s: %s", region, exc)
            raise
        return resources


class ECSServiceCollector(BaseCollector):
    service_name = "ecs"
    resource_type = ResourceType.ECS_SERVICE

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)

            # Get all cluster ARNs first
            cluster_arns: List[str] = []
            paginator = client.get_paginator("list_clusters")
            for page in paginator.paginate():
                cluster_arns.extend(page.get("clusterArns", []))

            for cluster_arn in cluster_arns:
                try:
                    service_arns: List[str] = []
                    svc_paginator = client.get_paginator("list_services")
                    for page in svc_paginator.paginate(cluster=cluster_arn):
                        service_arns.extend(page.get("serviceArns", []))

                    for i in range(0, len(service_arns), _DESCRIBE_BATCH):
                        batch = service_arns[i : i + _DESCRIBE_BATCH]
                        try:
                            resp = client.describe_services(
                                cluster=cluster_arn,
                                services=batch,
                                include=["TAGS"],
                            )
                            for svc in resp.get("services", []):
                                tags = self._tags_to_dict(
                                    svc.get("tags"),
                                    key_field="key",
                                    value_field="value",
                                )
                                svc_name = svc.get("serviceName", "")
                                arn = svc.get("serviceArn", "")
                                resources.append(
                                    InventoryResource(
                                        resource_id=arn or svc_name,
                                        resource_type=self.resource_type,
                                        name=self._name_from_tags(tags) or svc_name,
                                        region=region,
                                        status=svc.get("status"),
                                        arn=arn,
                                        tags=tags,
                                        created_at=svc.get("createdAt"),
                                        extra={
                                            "cluster_arn": cluster_arn,
                                            "desired_count": svc.get("desiredCount"),
                                            "running_count": svc.get("runningCount"),
                                            "pending_count": svc.get("pendingCount"),
                                            "launch_type": svc.get("launchType"),
                                            "task_definition": svc.get("taskDefinition"),
                                            "scheduling_strategy": svc.get("schedulingStrategy"),
                                        },
                                    )
                                )
                        except Exception as exc:
                            logger.error(
                                "ECS describe_services batch failed in %s: %s", region, exc
                            )
                except Exception as exc:
                    logger.warning(
                        "ECS services unavailable for cluster %s in %s: %s",
                        cluster_arn,
                        region,
                        exc,
                    )

        except Exception as exc:
            logger.error("ECS service collector failed in %s: %s", region, exc)
            raise
        return resources
