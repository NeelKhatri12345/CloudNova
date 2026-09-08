"""
SNS topic collector.

list_topics returns only ARNs; get_topic_attributes provides additional
details.  Tags require list_tags_for_resource (available since 2017).
Topics have no "status" per se — if they exist they are active.
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class SNSTopicCollector(BaseCollector):
    service_name = "sns"
    resource_type = ResourceType.SNS_TOPIC

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            topics = self._paginate(client, "list_topics", "Topics")

            logger.info(
                "SNS list_topics returned %d topic(s) in %s", len(topics), region
            )

            for topic in topics:
                arn = topic.get("TopicArn", "")
                if not arn:
                    continue
                # Derive a human-friendly name from the ARN (last segment)
                name = arn.split(":")[-1] if ":" in arn else arn
                tags = self._get_topic_tags(client, arn)
                attrs = self._get_topic_attributes(client, arn)
                resources.append(
                    InventoryResource(
                        resource_id=arn,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or name,
                        region=region,
                        status="active",
                        arn=arn,
                        tags=tags,
                        extra={
                            "display_name": attrs.get("DisplayName"),
                            "subscriptions_confirmed": attrs.get("SubscriptionsConfirmed"),
                            "subscriptions_pending": attrs.get("SubscriptionsPending"),
                            "fifo_topic": attrs.get("FifoTopic") == "true",
                            "content_deduplication": attrs.get("ContentBasedDeduplication") == "true",
                        },
                    )
                )
        except Exception as exc:
            logger.error("SNS collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_topic_tags(client, arn: str) -> dict:
        try:
            resp = client.list_tags_for_resource(ResourceArn=arn)
            return {t["Key"]: t["Value"] for t in resp.get("Tags", [])}
        except Exception:
            return {}

    @staticmethod
    def _get_topic_attributes(client, arn: str) -> dict:
        try:
            resp = client.get_topic_attributes(TopicArn=arn)
            return resp.get("Attributes", {})
        except Exception:
            return {}
