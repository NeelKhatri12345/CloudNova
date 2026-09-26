"""
S3 bucket collector.

S3 is a global service; ListBuckets returns all buckets regardless of
the region the client points at.  We fetch each bucket's region via
GetBucketLocation and attach it, but the collector is only called once
(with the account's default region) from InventoryService.
"""

from typing import List, Optional

from botocore.exceptions import BotoCoreError, ClientError

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class S3Collector(BaseCollector):
    service_name = "s3"
    resource_type = ResourceType.S3_BUCKET

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        client = self._get_client(region_name=region)
        try:
            response = client.list_buckets()
        except ClientError as exc:
            self.client_factory.handle_client_error(
                exc,
                service=self.service_name,
                operation="list_buckets",
                default_message="S3 collector API call failed",
            )
        except BotoCoreError as exc:
            self.client_factory.handle_boto_error(
                exc,
                service=self.service_name,
                operation="list_buckets",
                default_message="S3 collector API call failed",
            )

        buckets = response.get("Buckets", [])

        logger.info("S3 list_buckets returned %d bucket(s)", len(buckets))

        for bucket in buckets:
            bucket_name = bucket.get("Name")
            if not bucket_name:
                logger.warning("Skipping S3 bucket entry without Name")
                continue
            try:
                bucket_region = self._get_bucket_region(client, bucket_name) or region
                tags = self._get_bucket_tags(client, bucket_name)
                lifecycle_extra = self._get_bucket_lifecycle_extra(client, bucket_name)
                arn = f"arn:aws:s3:::{bucket_name}"
                resources.append(
                    InventoryResource(
                        resource_id=bucket_name,
                        resource_type=self.resource_type,
                        name=bucket_name,
                        region=bucket_region,
                        status="available",
                        arn=arn,
                        tags=tags,
                        created_at=bucket.get("CreationDate"),
                        extra=lifecycle_extra,
                    )
                )
            except Exception as exc:
                logger.error("Failed to normalize S3 bucket %s: %s", bucket_name, exc)

        return resources

    @staticmethod
    def _get_bucket_region(client, bucket_name: str) -> Optional[str]:
        try:
            loc = client.get_bucket_location(Bucket=bucket_name)
            return loc.get("LocationConstraint") or "us-east-1"
        except Exception as exc:
            logger.debug("Could not resolve region for bucket %s: %s", bucket_name, exc)
            return None

    @staticmethod
    def _get_bucket_tags(client, bucket_name: str) -> dict:
        try:
            resp = client.get_bucket_tagging(Bucket=bucket_name)
            return {t["Key"]: t["Value"] for t in resp.get("TagSet", [])}
        except Exception:
            return {}

    @staticmethod
    def _get_bucket_lifecycle_extra(client, bucket_name: str) -> dict:
        """Return lifecycle metadata for inventory ``extra`` / ``resource_metadata``."""
        try:
            resp = client.get_bucket_lifecycle_configuration(Bucket=bucket_name)
            rules = resp.get("Rules") or []
            rule_count = len(rules)
            if rule_count == 0:
                return {
                    "has_lifecycle_rules": False,
                    "lifecycle_rule_count": 0,
                    "lifecycle_status": "none",
                }
            return {
                "has_lifecycle_rules": True,
                "lifecycle_rule_count": rule_count,
                "lifecycle_status": "configured",
            }
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "NoSuchLifecycleConfiguration":
                return {
                    "has_lifecycle_rules": False,
                    "lifecycle_rule_count": 0,
                    "lifecycle_status": "none",
                }
            logger.warning(
                "Could not fetch lifecycle configuration for bucket %s: %s",
                bucket_name,
                code or exc,
            )
            return {"lifecycle_metadata_status": "unavailable"}
        except BotoCoreError as exc:
            logger.warning(
                "Could not fetch lifecycle configuration for bucket %s: %s",
                bucket_name,
                exc,
            )
            return {"lifecycle_metadata_status": "unavailable"}
        except Exception as exc:
            logger.warning(
                "Could not fetch lifecycle configuration for bucket %s: %s",
                bucket_name,
                exc,
            )
            return {"lifecycle_metadata_status": "unavailable"}
