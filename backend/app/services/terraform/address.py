"""
Build exact Terraform resource addresses from state metadata.
"""
from __future__ import annotations

from typing import Any, Optional, Union


def build_terraform_address(
    *,
    module: str,
    resource_type: str,
    name: str,
    index_key: Optional[Union[int, str]] = None,
) -> str:
    """Return the full Terraform address preserving module and index segments."""
    prefix = f"{module}." if module else ""
    base = f"{prefix}{resource_type}.{name}"
    if index_key is None:
        return base
    if isinstance(index_key, str):
        return f'{base}["{index_key}"]'
    return f"{base}[{index_key}]"


def module_path_from_list(path: list[str]) -> str:
    """Convert a v3 module path list to a module prefix string."""
    if not path or path == ["root"]:
        return ""
    segments = []
    for part in path:
        if part == "root":
            continue
        segments.append(f'module.{part}')
    return ".".join(segments)
