"""
OpenSearch Service domain collector.

Collects domain metadata via es:ListDomainNames + es:DescribeDomains.

boto3 client: uses the ``"opensearch"`` service name (the current boto3 client for
Amazon OpenSearch Service).  The IAM action namespace remains ``es:*`` for backward
compatibility — AWS did not rename the IAM prefix when the service was rebranded.
"""

from __future__ import annotations

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class OpenSearchCollector(BaseCollector):
    service_name = "opensearch"
    resource_type = ResourceType.OPENSEARCH_DOMAIN

    def _get_client(self, service_name=None, region_name=None):
        # Use "opensearch" boto3 client (covers OpenSearch Service)
        return super()._get_client(service_name="opensearch", region_name=region_name)

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            # list_domain_names returns all domain names for this region
            resp = client.list_domain_names()
            domain_names = [d["DomainName"] for d in resp.get("DomainNames", [])]

            if not domain_names:
                return resources

            logger.info(
                "OpenSearch list_domain_names returned %d domain(s) in %s",
                len(domain_names),
                region,
            )

            # Describe up to 5 domains at a time
            batch_size = 5
            for i in range(0, len(domain_names), batch_size):
                batch = domain_names[i : i + batch_size]
                try:
                    desc_resp = client.describe_domains(DomainNames=batch)
                    for domain in desc_resp.get("DomainStatusList", []):
                        resource = self._normalize_domain(domain, region, client=client)
                        if resource:
                            resources.append(resource)
                except Exception as exc:
                    logger.error("OpenSearch describe_domains batch failed in %s: %s", region, exc)

        except Exception as exc:
            logger.error("OpenSearch collector failed in %s: %s", region, exc)
            raise
        return resources

    def _normalize_domain(
        self, domain: dict, region: str, *, client=None
    ) -> InventoryResource | None:
        try:
            domain_name = domain.get("DomainName", "")
            arn = domain.get("ARN", "")
            cluster_cfg = domain.get("ClusterConfig", {})
            ebs_cfg = domain.get("EBSOptions", {})
            tags = self._get_domain_tags(arn, client=client)

            instance_type = cluster_cfg.get("InstanceType", "")
            instance_count = cluster_cfg.get("InstanceCount", 1)
            dedicated_master = cluster_cfg.get("DedicatedMasterEnabled", False)
            master_type = cluster_cfg.get("DedicatedMasterType") if dedicated_master else None
            master_count = cluster_cfg.get("DedicatedMasterCount") if dedicated_master else None

            ebs_enabled = ebs_cfg.get("EBSEnabled", False)
            volume_type = ebs_cfg.get("VolumeType") if ebs_enabled else None
            volume_size_gb = ebs_cfg.get("VolumeSize") if ebs_enabled else None

            status = "active"
            processing = domain.get("Processing", False)
            upgrade_processing = domain.get("UpgradeProcessing", False)
            if processing or upgrade_processing:
                status = "processing"

            return InventoryResource(
                resource_id=domain_name,
                resource_type=self.resource_type,
                name=domain_name,
                region=region,
                status=status,
                arn=arn or None,
                tags=tags,
                extra={
                    "instance_type": instance_type,
                    "instance_count": instance_count,
                    "dedicated_master_enabled": dedicated_master,
                    "master_instance_type": master_type,
                    "master_instance_count": master_count,
                    "ebs_enabled": ebs_enabled,
                    "volume_type": volume_type,
                    "volume_size_gb": volume_size_gb,
                    "engine_version": domain.get("EngineVersion"),
                    "encryption_at_rest": domain.get("EncryptionAtRestOptions", {}).get(
                        "Enabled", False
                    ),
                    "node_to_node_encryption": domain.get("NodeToNodeEncryptionOptions", {}).get(
                        "Enabled", False
                    ),
                    "vpc_enabled": bool(domain.get("VPCOptions")),
                },
            )
        except Exception as exc:
            logger.error("OpenSearch domain normalization failed: %s", exc)
            return None

    def _get_domain_tags(self, arn: str, *, client=None) -> dict:
        """Fetch domain tags via es:ListTags.

        Tags are not included in describe_domains, so a separate call is needed.
        Failures (e.g. AccessDenied) are caught and logged — the domain record
        is still persisted with an empty tags dict.
        """
        if not arn:
            return {}
        try:
            _client = client or self._get_client(region_name=None)
            resp = _client.list_tags(ARN=arn)
            tag_list = resp.get("TagList", [])
            return {t["Key"]: t["Value"] for t in tag_list}
        except Exception as exc:
            logger.debug("OpenSearch list_tags failed for %s (non-fatal): %s", arn, exc)
            return {}
            resp = _client.list_tags(ARN=arn)
            tag_list = resp.get("TagList", [])
            return {t["Key"]: t["Value"] for t in tag_list}
        except Exception as exc:
            logger.debug("OpenSearch list_tags failed for %s (non-fatal): %s", arn, exc)
            return {}
