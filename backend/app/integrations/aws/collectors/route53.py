"""
Route 53 Hosted Zone collector (global service).

Route 53 is global — hosted zones are account-wide, not regional.
This collector is registered as a GLOBAL_COLLECTOR and runs once per sync.
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class Route53Collector(BaseCollector):
    service_name = "route53"
    resource_type = ResourceType.ROUTE53_HOSTED_ZONE

    def collect(self, region: str) -> List[InventoryResource]:
        """
        ``region`` is ignored — Route 53 is a global service.
        Resources are recorded with region="global".
        """
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name="us-east-1")
            zones = self._paginate(client, "list_hosted_zones", "HostedZones")

            logger.info(
                "Route53 list_hosted_zones returned %d zone(s)", len(zones)
            )

            for zone in zones:
                zone_id_raw = zone.get("Id", "")
                # /hostedzone/Z1234EXAMPLE → Z1234EXAMPLE
                zone_id = zone_id_raw.rsplit("/", 1)[-1] if "/" in zone_id_raw else zone_id_raw
                zone_name = zone.get("Name", zone_id)
                tags = self._get_zone_tags(client, zone_id)
                resources.append(
                    InventoryResource(
                        resource_id=zone_id,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or zone_name,
                        region="global",
                        status="active",
                        arn=f"arn:aws:route53:::hostedzone/{zone_id}",
                        tags=tags,
                        extra={
                            "name": zone_name,
                            "private_zone": zone.get("Config", {}).get("PrivateZone"),
                            "record_count": zone.get("ResourceRecordSetCount"),
                            "comment": zone.get("Config", {}).get("Comment"),
                        },
                    )
                )
        except Exception as exc:
            logger.error("Route53 collector failed: %s", exc)
            raise
        return resources

    @staticmethod
    def _get_zone_tags(client, zone_id: str) -> dict:
        try:
            resp = client.list_tags_for_resource(
                ResourceType="hostedzone", ResourceId=zone_id
            )
            tag_list = resp.get("ResourceTagSet", {}).get("Tags", [])
            return {t["Key"]: t["Value"] for t in tag_list}
        except Exception:
            return {}
