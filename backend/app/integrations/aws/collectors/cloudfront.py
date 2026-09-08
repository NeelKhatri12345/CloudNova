"""
CloudFront distribution collector (global service).

CloudFront is global — distributions exist across all regions but are managed
through a single global endpoint (no region parameter).  This collector is
registered as a GLOBAL_COLLECTOR and runs once per sync.
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class CloudFrontCollector(BaseCollector):
    service_name = "cloudfront"
    resource_type = ResourceType.CLOUDFRONT_DISTRIBUTION

    def collect(self, region: str) -> List[InventoryResource]:
        """
        ``region`` is ignored for CloudFront; the client always connects to
        the global endpoint.  The resource region is recorded as "global".
        """
        resources: List[InventoryResource] = []
        try:
            # CloudFront requires us-east-1 as endpoint region
            client = self._get_client(region_name="us-east-1")
            distributions = self._paginate(
                client, "list_distributions", "DistributionList"
            )
            # list_distributions returns a DistributionList dict, not a flat list
            # The paginator unwraps one level; items come back as the dict itself.
            # Handle both the paginated wrapper and direct item list.
            items: List[dict] = []
            for item in distributions:
                if isinstance(item, dict) and "Items" in item:
                    items.extend(item.get("Items", []))
                elif isinstance(item, dict) and "Id" in item:
                    items.append(item)

            logger.info(
                "CloudFront list_distributions returned %d distribution(s)", len(items)
            )

            for dist in items:
                dist_id = dist.get("Id", "")
                arn = dist.get("ARN", "")
                tags = self._get_distribution_tags(client, arn)
                config = dist.get("DefaultCacheBehavior", {})
                origins = dist.get("Origins", {}).get("Items", [])
                resources.append(
                    InventoryResource(
                        resource_id=dist_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or dist.get("Comment") or dist_id,
                        region="global",
                        status=dist.get("Status"),
                        arn=arn,
                        tags=tags,
                        created_at=dist.get("LastModifiedTime"),
                        extra={
                            "domain_name": dist.get("DomainName"),
                            "enabled": dist.get("Enabled"),
                            "price_class": dist.get("PriceClass"),
                            "http_version": dist.get("HttpVersion"),
                            "origin_count": len(origins),
                            "aliases": dist.get("Aliases", {}).get("Items", []),
                            "viewer_certificate": config.get("ViewerProtocolPolicy"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("CloudFront collector failed: %s", exc)
            raise
        return resources

    @staticmethod
    def _get_distribution_tags(client, arn: str) -> dict:
        if not arn:
            return {}
        try:
            resp = client.list_tags_for_resource(Resource=arn)
            tag_list = resp.get("Tags", {}).get("Items", [])
            return {t["Key"]: t["Value"] for t in tag_list}
        except Exception:
            return {}
