"""
Parse Terraform resource addresses into structural components.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Union

_NAME_INDEX = re.compile(
    r"^(?P<name>[^.\[]+)(?:\[(?P<index>[^\]]+)\])?$"
)


@dataclass(frozen=True)
class ParsedTerraformAddress:
    """Parsed components of a Terraform resource address."""

    full_address: str
    module_prefix: str
    resource_type: str
    resource_name: str
    index_key: Optional[Union[int, str]] = None


def parse_terraform_address(
    address: str,
    *,
    expected_resource_type: Optional[str] = None,
) -> ParsedTerraformAddress:
    """Parse a Terraform address into module prefix, type, name, and optional index."""
    if not address:
        raise ValueError("Terraform address must not be empty.")

    resource_type = expected_resource_type
    if resource_type is None:
        # Generic fallback: last two dot segments before optional index.
        if "." not in address:
            raise ValueError(f"Invalid Terraform address: {address}")
        body, resource_name_part = address.rsplit(".", 1)
        if "." in body:
            module_prefix, resource_type = body.rsplit(".", 1)
        else:
            module_prefix = ""
            resource_type = body
        name_match = _NAME_INDEX.match(resource_name_part)
        if name_match is None:
            raise ValueError(f"Invalid Terraform address: {address}")
        return _build_parsed(address, module_prefix, resource_type, name_match)

    anchor = f"{resource_type}."
    if address.startswith(anchor):
        module_prefix = ""
        rest = address[len(anchor) :]
    else:
        needle = f".{anchor}"
        idx = address.find(needle)
        if idx < 0:
            raise ValueError(f"Address does not contain '{anchor}': {address}")
        module_prefix = address[:idx]
        rest = address[idx + len(needle) :]

    name_match = _NAME_INDEX.match(rest)
    if name_match is None:
        raise ValueError(f"Invalid Terraform address suffix: {address}")

    return _build_parsed(address, module_prefix, resource_type, name_match)


def _build_parsed(
    full_address: str,
    module_prefix: str,
    resource_type: str,
    name_match: re.Match,
) -> ParsedTerraformAddress:
    index_raw = name_match.group("index")
    index_key: Optional[Union[int, str]] = None
    if index_raw is not None:
        stripped = index_raw.strip()
        if stripped.startswith('"') and stripped.endswith('"'):
            index_key = stripped[1:-1]
        elif stripped.isdigit():
            index_key = int(stripped)
        else:
            index_key = stripped

    return ParsedTerraformAddress(
        full_address=full_address,
        module_prefix=module_prefix,
        resource_type=resource_type,
        resource_name=name_match.group("name"),
        index_key=index_key,
    )
