"""
AWS Secrets Manager secret collector.
"""

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class SecretsManagerCollector(BaseCollector):
    service_name = "secretsmanager"
    resource_type = ResourceType.SECRETS_MANAGER_SECRET

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            secrets = self._paginate(client, "list_secrets", "SecretList")

            logger.info(
                "SecretsManager list_secrets returned %d secret(s) in %s",
                len(secrets),
                region,
            )

            for secret in secrets:
                arn = secret.get("ARN", "")
                name = secret.get("Name", "")
                tags = self._tags_to_dict(secret.get("Tags"))
                # Deleted secrets have a DeletedDate; mark them deleted rather
                # than omitting them so stale pruning works correctly.
                if secret.get("DeletedDate"):
                    status = "deleted"
                else:
                    status = "active"
                resources.append(
                    InventoryResource(
                        resource_id=arn or name,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or name,
                        region=region,
                        status=status,
                        arn=arn,
                        tags=tags,
                        created_at=secret.get("CreatedDate"),
                        extra={
                            "description": secret.get("Description"),
                            "rotation_enabled": secret.get("RotationEnabled"),
                            "kms_key_id": secret.get("KmsKeyId"),
                            "last_rotated": str(secret.get("LastRotatedDate", "")),
                            "last_accessed": str(secret.get("LastAccessedDate", "")),
                        },
                    )
                )
        except Exception as exc:
            logger.error("SecretsManager collector failed in %s: %s", region, exc)
            raise
        return resources
