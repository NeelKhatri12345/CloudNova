"""
SQS queue collector.

list_queues returns URLs; get_queue_attributes fetches details.
Tags require list_queue_tags.  Queues have no lifecycle status — existing
queues are considered "active".
"""
from datetime import datetime, timezone
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)

_ATTR_NAMES = [
    "QueueArn",
    "ApproximateNumberOfMessages",
    "ApproximateNumberOfMessagesNotVisible",
    "CreatedTimestamp",
    "LastModifiedTimestamp",
    "VisibilityTimeout",
    "MessageRetentionPeriod",
    "FifoQueue",
    "ContentBasedDeduplication",
]


class SQSQueueCollector(BaseCollector):
    service_name = "sqs"
    resource_type = ResourceType.SQS_QUEUE

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)

            # list_queues is paginated via NextToken; max 1000 per call
            queue_urls: List[str] = []
            paginator = client.get_paginator("list_queues")
            for page in paginator.paginate():
                queue_urls.extend(page.get("QueueUrls", []))

            logger.info(
                "SQS list_queues returned %d queue(s) in %s", len(queue_urls), region
            )

            for url in queue_urls:
                try:
                    # Derive name from URL (last segment)
                    queue_name = url.rstrip("/").split("/")[-1]
                    attrs = self._get_queue_attrs(client, url)
                    arn = attrs.get("QueueArn", "")
                    tags = self._get_queue_tags(client, url)

                    created_at = None
                    ts = attrs.get("CreatedTimestamp")
                    if ts:
                        try:
                            created_at = datetime.fromtimestamp(int(ts), tz=timezone.utc)
                        except Exception:
                            pass

                    resources.append(
                        InventoryResource(
                            resource_id=url,
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags) or queue_name,
                            region=region,
                            status="active",
                            arn=arn,
                            tags=tags,
                            created_at=created_at,
                            extra={
                                "fifo": attrs.get("FifoQueue") == "true",
                                "messages_available": attrs.get(
                                    "ApproximateNumberOfMessages"
                                ),
                                "messages_in_flight": attrs.get(
                                    "ApproximateNumberOfMessagesNotVisible"
                                ),
                                "visibility_timeout": attrs.get("VisibilityTimeout"),
                                "retention_seconds": attrs.get("MessageRetentionPeriod"),
                            },
                        )
                    )
                except Exception as exc:
                    logger.error(
                        "SQS queue %s failed in %s: %s", url, region, exc
                    )

        except Exception as exc:
            logger.error("SQS collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_queue_attrs(client, url: str) -> dict:
        try:
            resp = client.get_queue_attributes(
                QueueUrl=url, AttributeNames=_ATTR_NAMES
            )
            return resp.get("Attributes", {})
        except Exception:
            return {}

    @staticmethod
    def _get_queue_tags(client, url: str) -> dict:
        try:
            resp = client.list_queue_tags(QueueUrl=url)
            return resp.get("Tags", {})
        except Exception:
            return {}
