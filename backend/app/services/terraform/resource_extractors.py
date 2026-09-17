"""
Resource-specific AWS identifier extraction from Terraform state attributes.

Only extracts non-sensitive identifiers needed for inventory correlation.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from app.schemas.inventory import ResourceType

# Terraform resource type → CloudNova inventory resource_type
TF_TO_CLOUD_RESOURCE_TYPE: Dict[str, str] = {
    "aws_ebs_volume": ResourceType.EBS_VOLUME.value,
    "aws_instance": ResourceType.EC2_INSTANCE.value,
    "aws_s3_bucket": ResourceType.S3_BUCKET.value,
}

# CloudNova inventory resource_type → supported Terraform types
CLOUD_TO_TF_TYPES: Dict[str, list[str]] = {
    ResourceType.EBS_VOLUME.value: ["aws_ebs_volume"],
    ResourceType.EC2_INSTANCE.value: ["aws_instance"],
    ResourceType.S3_BUCKET.value: ["aws_s3_bucket"],
}

SUPPORTED_TF_RESOURCE_TYPES = frozenset(TF_TO_CLOUD_RESOURCE_TYPE.keys())


def _extract_ebs_volume(attrs: Dict[str, Any]) -> Optional[str]:
    value = attrs.get("id")
    if isinstance(value, str) and value.startswith("vol-"):
        return value
    return None


def _extract_instance(attrs: Dict[str, Any]) -> Optional[str]:
    value = attrs.get("id")
    if isinstance(value, str) and value.startswith("i-"):
        return value
    return None


def _extract_s3_bucket(attrs: Dict[str, Any]) -> Optional[str]:
    for key in ("bucket", "id"):
        value = attrs.get(key)
        if isinstance(value, str) and value:
            return value
    return None


_EXTRACTORS: Dict[str, Callable[[Dict[str, Any]], Optional[str]]] = {
    "aws_ebs_volume": _extract_ebs_volume,
    "aws_instance": _extract_instance,
    "aws_s3_bucket": _extract_s3_bucket,
}


def extract_aws_resource_id(
    terraform_resource_type: str,
    attributes: Dict[str, Any],
) -> Optional[str]:
    """Return the AWS resource identifier for a supported Terraform resource type."""
    extractor = _EXTRACTORS.get(terraform_resource_type)
    if extractor is None:
        return None
    return extractor(attributes)


def extract_region(terraform_resource_type: str, attributes: Dict[str, Any]) -> Optional[str]:
    """Best-effort region extraction when present in state attributes."""
    for key in ("region", "availability_zone"):
        value = attributes.get(key)
        if isinstance(value, str) and value:
            if key == "availability_zone" and len(value) > 1:
                return value[:-1]
            return value
    return None
