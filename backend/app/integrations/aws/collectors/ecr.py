"""
ECR (Elastic Container Registry) repository collector.

Collects repository metadata and image counts via ecr:DescribeRepositories
and ecr:ListImages.  Image-level size requires ecr:DescribeImages (optional).
"""
from __future__ import annotations

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class ECRCollector(BaseCollector):
    service_name = "ecr"
    resource_type = ResourceType.ECR_REPOSITORY

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            repos = self._paginate(client, "describe_repositories", "repositories")
            logger.info(
                "ECR describe_repositories returned %d repo(s) in %s",
                len(repos),
                region,
            )
            for repo in repos:
                arn = repo.get("repositoryArn", "")
                repo_name = repo.get("repositoryName", "")
                repo_uri = repo.get("repositoryUri", "")

                tags = self._get_repo_tags(client, arn)
                image_count, untagged_count, oldest_pushed = self._get_image_summary(
                    client, repo_name
                )

                resources.append(
                    InventoryResource(
                        resource_id=repo_name,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or repo_name,
                        region=region,
                        status="active",
                        arn=arn or None,
                        tags=tags,
                        created_at=repo.get("createdAt"),
                        extra={
                            "repository_uri": repo_uri,
                            "image_tag_mutability": repo.get("imageTagMutability"),
                            "scan_on_push": repo.get("imageScanningConfiguration", {}).get(
                                "scanOnPush", False
                            ),
                            "encryption_type": repo.get("encryptionConfiguration", {}).get(
                                "encryptionType"
                            ),
                            "image_count": image_count,
                            "untagged_image_count": untagged_count,
                            "oldest_image_pushed_at": oldest_pushed,
                        },
                    )
                )
        except Exception as exc:
            logger.error("ECR collector failed in %s: %s", region, exc)
            raise
        return resources

    def _get_repo_tags(self, client, arn: str) -> dict:
        if not arn:
            return {}
        try:
            resp = client.list_tags_for_resource(resourceArn=arn)
            return {t["Key"]: t["Value"] for t in resp.get("tags", [])}
        except Exception:
            return {}

    # Maximum number of image details to retrieve per DescribeImages call.
    # AWS allows up to 100 per batch; we honour this limit while paginating.
    _DESCRIBE_IMAGES_BATCH_SIZE = 100

    def _get_image_summary(
        self, client, repo_name: str
    ) -> tuple[int, int, str | None]:
        """Return (total_images, untagged_count, oldest_pushed_at_iso).

        Uses paginated DescribeImages to examine all images, not just the first
        100, so the oldest pushed-at date is always accurate regardless of
        repository size.
        """
        try:
            images = self._paginate(
                client,
                "list_images",
                "imageIds",
                repositoryName=repo_name,
            )
            total = len(images)
            untagged = sum(1 for img in images if not img.get("imageTag"))
            if total == 0:
                return 0, 0, None
            oldest = self._get_oldest_image_date(client, repo_name, images)
            return total, untagged, oldest
        except Exception as exc:
            logger.debug(
                "ECR image listing failed for %s (non-fatal): %s", repo_name, exc
            )
            return 0, 0, None

    def _get_oldest_image_date(
        self, client, repo_name: str, image_ids: list
    ) -> str | None:
        """Paginate DescribeImages in batches of _DESCRIBE_IMAGES_BATCH_SIZE.

        Examines all image IDs so the returned date is the true oldest across
        the entire repository.
        """
        oldest_dt = None
        batch_size = self._DESCRIBE_IMAGES_BATCH_SIZE
        for i in range(0, len(image_ids), batch_size):
            batch = image_ids[i : i + batch_size]
            try:
                resp = client.describe_images(
                    repositoryName=repo_name,
                    imageIds=batch,
                )
                for detail in resp.get("imageDetails", []):
                    pushed_at = detail.get("imagePushedAt")
                    if pushed_at is None:
                        continue
                    if oldest_dt is None or pushed_at < oldest_dt:
                        oldest_dt = pushed_at
            except Exception as exc:
                logger.debug(
                    "ECR describe_images batch failed for %s (non-fatal): %s",
                    repo_name,
                    exc,
                )
        if oldest_dt is None:
            return None
        return oldest_dt.isoformat() if hasattr(oldest_dt, "isoformat") else str(oldest_dt)
