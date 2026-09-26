"""
AWS Certificate Manager (ACM) certificate collector.
"""

from typing import List

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class ACMCollector(BaseCollector):
    service_name = "acm"
    resource_type = ResourceType.ACM_CERTIFICATE

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        try:
            client = self._get_client(region_name=region)
            certs = self._paginate(client, "list_certificates", "CertificateSummaryList")

            logger.info(
                "ACM list_certificates returned %d certificate(s) in %s",
                len(certs),
                region,
            )

            for cert in certs:
                arn = cert.get("CertificateArn", "")
                domain = cert.get("DomainName", "")
                status = cert.get("Status", "")
                tags = self._get_cert_tags(client, arn)
                resources.append(
                    InventoryResource(
                        resource_id=arn or domain,
                        resource_type=self.resource_type,
                        name=self._name_from_tags(tags) or domain,
                        region=region,
                        status=status,
                        arn=arn,
                        tags=tags,
                        extra={
                            "domain_name": domain,
                            "subject_alternative_names": cert.get(
                                "SubjectAlternativeNameSummaries", []
                            ),
                            "type": cert.get("Type"),
                            "renewal_eligibility": cert.get("RenewalEligibility"),
                            "key_algorithm": cert.get("KeyAlgorithm"),
                            "in_use_by_count": len(cert.get("InUseBy", [])),
                        },
                    )
                )
        except Exception as exc:
            logger.error("ACM collector failed in %s: %s", region, exc)
            raise
        return resources

    @staticmethod
    def _get_cert_tags(client, arn: str) -> dict:
        if not arn:
            return {}
        try:
            resp = client.list_tags_for_certificate(CertificateArn=arn)
            return {t["Key"]: t["Value"] for t in resp.get("Tags", [])}
        except Exception:
            return {}
