"""
AWS KMS customer-managed key collector.

Only customer-managed keys (KeyManager == "CUSTOMER") are collected.
AWS-managed and AWS-owned keys are filtered out to avoid noise and
potential permission errors (many are not accessible via DescribeKey).
"""
from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class KMSCollector(BaseCollector):
    service_name = "kms"
    resource_type = ResourceType.KMS_KEY

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            keys = self._paginate(client, "list_keys", "Keys")

            logger.info(
                "KMS list_keys returned %d key(s) in %s", len(keys), region
            )

            for key_stub in keys:
                key_id = key_stub.get("KeyId", "")
                key_arn = key_stub.get("KeyArn", "")
                try:
                    resp = client.describe_key(KeyId=key_id)
                    meta = resp.get("KeyMetadata", {})
                    # Skip AWS-managed and AWS-owned keys
                    if meta.get("KeyManager") != "CUSTOMER":
                        continue
                    tags = self._get_key_tags(client, key_id)
                    resources.append(
                        InventoryResource(
                            resource_id=key_id,
                            resource_type=self.resource_type,
                            name=self._name_from_tags(tags) or meta.get("Description") or key_id,
                            region=region,
                            status=meta.get("KeyState"),
                            arn=key_arn,
                            tags=tags,
                            created_at=meta.get("CreationDate"),
                            extra={
                                "description": meta.get("Description"),
                                "key_usage": meta.get("KeyUsage"),
                                "key_spec": meta.get("KeySpec"),
                                "origin": meta.get("Origin"),
                                "multi_region": meta.get("MultiRegion"),
                                "deletion_date": str(meta.get("DeletionDate", "")),
                                "enabled": meta.get("Enabled"),
                                "rotation_enabled": self._check_rotation(client, key_id),
                            },
                        )
                    )
                except Exception as exc:
                    logger.debug(
                        "KMS describe_key skipped %s in %s: %s", key_id, region, exc
                    )

        except Exception as exc:
            logger.error("KMS collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_key_tags(client, key_id: str) -> dict:
        try:
            resp = client.list_resource_tags(KeyId=key_id)
            return {t["TagKey"]: t["TagValue"] for t in resp.get("Tags", [])}
        except Exception:
            return {}

    @staticmethod
    def _check_rotation(client, key_id: str) -> bool:
        try:
            resp = client.get_key_rotation_status(KeyId=key_id)
            return resp.get("KeyRotationEnabled", False)
        except Exception:
            return False
