"""
CloudWatch Log Groups collector.

Collects log group metadata including retention policy and stored bytes via
logs:DescribeLogGroups.
"""

from __future__ import annotations

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)

# CloudWatch Logs pricing per GB per month (US East 1, approximate)
_CW_LOGS_STORAGE_COST_PER_GB_PER_MONTH = 0.03


class CloudWatchLogGroupCollector(BaseCollector):
    service_name = "logs"
    resource_type = ResourceType.CLOUDWATCH_LOG_GROUP

    def _get_client(self, service_name=None, region_name=None):
        # Override to use "logs" as the boto3 service name
        return super()._get_client(service_name="logs", region_name=region_name)

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            groups = self._paginate(client, "describe_log_groups", "logGroups")
            logger.info(
                "CloudWatch describe_log_groups returned %d group(s) in %s",
                len(groups),
                region,
            )
            for group in groups:
                group_name = group.get("logGroupName", "")
                stored_bytes = group.get("storedBytes", 0) or 0
                stored_gb = stored_bytes / (1024**3)
                estimated_monthly_cost = round(
                    stored_gb * _CW_LOGS_STORAGE_COST_PER_GB_PER_MONTH, 4
                )

                # Fetch tags via logs:ListTagsLogGroup.  Failures (AccessDenied, etc.)
                # are caught so the log group record is still persisted with empty tags.
                tags = self._get_log_group_tags(client, group_name)

                resources.append(
                    InventoryResource(
                        resource_id=group_name,
                        resource_type=self.resource_type,
                        name=group_name,
                        region=region,
                        status="active",
                        arn=group.get("arn"),
                        tags=tags,
                        created_at=None,  # creation_time is epoch ms
                        extra={
                            "retention_in_days": group.get("retentionInDays"),
                            "stored_bytes": stored_bytes,
                            "stored_gb": round(stored_gb, 4),
                            "metric_filter_count": group.get("metricFilterCount", 0),
                            "estimated_monthly_cost_usd": estimated_monthly_cost,
                            "kms_key_id": group.get("kmsKeyId"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("CloudWatchLogGroup collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_log_group_tags(client, log_group_name: str) -> dict:
        """Fetch tags for a log group via logs:ListTagsLogGroup.

        Failures (e.g. AccessDenied) are caught — the log group record is still
        returned with an empty tags dict so recommendations are unaffected.
        """
        try:
            resp = client.list_tags_log_group(logGroupName=log_group_name)
            return dict(resp.get("tags", {}))
        except Exception as exc:
            logger.debug(
                "CloudWatch logs:ListTagsLogGroup failed for %s (non-fatal): %s",
                log_group_name,
                exc,
            )
            return {}
