"""
DynamoDB table collector.

list_tables returns only table names; a second describe_table call is needed
for status, ARN and capacity details.  We batch these so one region scan
costs O(N) DescribeTable calls.
"""
from typing import List

from botocore.exceptions import ClientError

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class DynamoDBCollector(BaseCollector):
    service_name = "dynamodb"
    resource_type = ResourceType.DYNAMODB_TABLE

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)

            # list_tables only returns table names, paginated by LastEvaluatedTableName
            table_names: List[str] = []
            paginator = client.get_paginator("list_tables")
            for page in paginator.paginate():
                table_names.extend(page.get("TableNames", []))

            logger.info(
                "DynamoDB list_tables returned %d table(s) in %s",
                len(table_names),
                region,
            )

            for name in table_names:
                try:
                    desc = client.describe_table(TableName=name)
                    table = desc["Table"]
                    tags = self._get_table_tags(client, table.get("TableArn", ""))
                    resources.append(
                        InventoryResource(
                            resource_id=name,
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags) or name,
                            region=region,
                            status=table.get("TableStatus"),
                            arn=table.get("TableArn"),
                            tags=tags,
                            created_at=table.get("CreationDateTime"),
                            extra={
                                "item_count": table.get("ItemCount"),
                                "size_bytes": table.get("TableSizeBytes"),
                                "billing_mode": table.get("BillingModeSummary", {}).get(
                                    "BillingMode", "PROVISIONED"
                                ),
                                "read_capacity": table.get(
                                    "ProvisionedThroughput", {}
                                ).get("ReadCapacityUnits"),
                                "write_capacity": table.get(
                                    "ProvisionedThroughput", {}
                                ).get("WriteCapacityUnits"),
                                "deletion_protection": table.get("DeletionProtectionEnabled"),
                                "global_table_version": table.get("GlobalTableVersion"),
                                "replicas": len(table.get("Replicas", [])),
                            },
                        )
                    )
                except Exception as exc:
                    logger.error(
                        "DynamoDB describe_table failed for %s in %s: %s",
                        name,
                        region,
                        exc,
                    )

        except Exception as exc:
            logger.error("DynamoDB collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_table_tags(client, arn: str) -> dict:
        if not arn:
            return {}
        try:
            resp = client.list_tags_of_resource(ResourceArn=arn)
            return {t["Key"]: t["Value"] for t in resp.get("Tags", [])}
        except Exception:
            return {}
