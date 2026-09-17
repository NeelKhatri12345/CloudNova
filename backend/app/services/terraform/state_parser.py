"""
Parse Terraform state JSON into sanitized index entries.

Never returns or logs raw sensitive attributes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Union

from app.services.terraform.address import build_terraform_address, module_path_from_list
from app.services.terraform.resource_extractors import (
    SUPPORTED_TF_RESOURCE_TYPES,
    TF_TO_CLOUD_RESOURCE_TYPE,
    extract_aws_resource_id,
    extract_region,
)


@dataclass(frozen=True)
class ParsedTerraformResource:
    terraform_resource_type: str
    terraform_address: str
    aws_resource_id: str
    cloud_resource_type: Optional[str]
    region: Optional[str]


def parse_terraform_state(state: Dict[str, Any]) -> List[ParsedTerraformResource]:
    """Parse Terraform state v3 or v4 into sanitized resource entries."""
    version = state.get("version")
    if version == 4:
        return _parse_state_v4(state)
    if version == 3:
        return _parse_state_v3(state)
    raise ValueError(f"Unsupported Terraform state version: {version!r}")


def _parse_state_v4(state: Dict[str, Any]) -> List[ParsedTerraformResource]:
    entries: List[ParsedTerraformResource] = []
    for resource in state.get("resources", []):
        if resource.get("mode") != "managed":
            continue
        resource_type = resource.get("type")
        if resource_type not in SUPPORTED_TF_RESOURCE_TYPES:
            continue
        module = resource.get("module") or ""
        name = resource.get("name")
        if not name:
            continue
        for instance in resource.get("instances", []):
            attrs = instance.get("attributes") or {}
            aws_id = extract_aws_resource_id(resource_type, attrs)
            if not aws_id:
                continue
            address = build_terraform_address(
                module=module,
                resource_type=resource_type,
                name=name,
                index_key=instance.get("index_key"),
            )
            entries.append(
                ParsedTerraformResource(
                    terraform_resource_type=resource_type,
                    terraform_address=address,
                    aws_resource_id=aws_id,
                    cloud_resource_type=TF_TO_CLOUD_RESOURCE_TYPE.get(resource_type),
                    region=extract_region(resource_type, attrs),
                )
            )
    return entries


def _parse_state_v3(state: Dict[str, Any]) -> List[ParsedTerraformResource]:
    entries: List[ParsedTerraformResource] = []
    for module in state.get("modules", []):
        module_prefix = module_path_from_list(module.get("path") or ["root"])
        resources = module.get("resources") or {}
        for address_suffix, resource in resources.items():
            if resource.get("type") not in SUPPORTED_TF_RESOURCE_TYPES:
                continue
            resource_type = resource["type"]
            attrs = resource.get("primary", {}).get("attributes") or {}
            aws_id = extract_aws_resource_id(resource_type, attrs)
            if not aws_id:
                continue
            # v3 address_suffix is typically "type.name" or "type.name-N"
            if module_prefix:
                terraform_address = f"{module_prefix}.{address_suffix}"
            else:
                terraform_address = address_suffix
            entries.append(
                ParsedTerraformResource(
                    terraform_resource_type=resource_type,
                    terraform_address=terraform_address,
                    aws_resource_id=aws_id,
                    cloud_resource_type=TF_TO_CLOUD_RESOURCE_TYPE.get(resource_type),
                    region=extract_region(resource_type, attrs),
                )
            )
    return entries


def detect_duplicate_aws_ids(entries: List[ParsedTerraformResource]) -> Dict[str, int]:
    """Return AWS resource IDs that appear more than once in the parsed state."""
    counts: Dict[str, int] = {}
    for entry in entries:
        counts[entry.aws_resource_id] = counts.get(entry.aws_resource_id, 0) + 1
    return {k: v for k, v in counts.items() if v > 1}
