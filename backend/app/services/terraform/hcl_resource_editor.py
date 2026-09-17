"""
Minimal HCL resource block location and attribute editing.

Only supports targeted in-block attribute replacement — not full HCL parsing.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from app.services.terraform.source_provider import TerraformSourceFile

_RESOURCE_HEADER = re.compile(
    r'^resource\s+"(?P<type>[^"]+)"\s+"(?P<name>[^"]+)"\s*\{',
    re.MULTILINE,
)
_TYPE_ATTR = re.compile(
    r'^(\s*)type\s*=\s*"(?P<value>[^"]+)"\s*$',
    re.MULTILINE,
)

SUPPORTED_EBS_TYPES = frozenset({"gp2", "gp3", "io1", "io2", "st1", "sc1"})


@dataclass(frozen=True)
class ResourceBlockMatch:
    """A located Terraform resource block within a source file."""

    file: TerraformSourceFile
    start: int
    end: int
    block_text: str


@dataclass(frozen=True)
class TypeAttributeChange:
    """Result of a type-attribute edit."""

    original_value: str
    proposed_value: str
    modified_content: str
    unified_diff: str
    change_type: str  # attribute_update | no_op


class HclResourceEditorError(Exception):
    """Raised when a resource block cannot be safely edited."""

    def __init__(self, message: str, *, code: str = "hcl_edit_failed") -> None:
        self.code = code
        super().__init__(message)


def locate_resource_block(
    files: List[TerraformSourceFile],
    resource_type: str,
    resource_name: str,
) -> ResourceBlockMatch:
    """Find exactly one resource block across source files."""
    matches: List[ResourceBlockMatch] = []
    for file in files:
        for match in _RESOURCE_HEADER.finditer(file.content):
            if match.group("type") != resource_type or match.group("name") != resource_name:
                continue
            start = match.start()
            end = _find_block_end(file.content, match.end() - 1)
            matches.append(
                ResourceBlockMatch(
                    file=file,
                    start=start,
                    end=end,
                    block_text=file.content[start:end],
                )
            )
    if not matches:
        raise HclResourceEditorError(
            f'Resource block "{resource_type}.{resource_name}" not found in Terraform source.',
            code="resource_block_not_found",
        )
    if len(matches) > 1:
        paths = sorted({m.file.relative_path for m in matches})
        raise HclResourceEditorError(
            f'Ambiguous resource block "{resource_type}.{resource_name}" found in: {paths}',
            code="ambiguous_resource_block",
        )
    return matches[0]


def change_ebs_volume_type(
    block: ResourceBlockMatch,
    *,
    expected_current: str,
    proposed: str,
) -> TypeAttributeChange:
    """Change only the `type` attribute inside a located resource block."""
    type_match = _TYPE_ATTR.search(block.block_text)
    if type_match is None:
        raise HclResourceEditorError(
            'Resource block does not contain a `type = "..."` attribute.',
            code="missing_type_attribute",
        )

    current = type_match.group("value")
    if current not in SUPPORTED_EBS_TYPES and current != expected_current:
        raise HclResourceEditorError(
            f'Unsupported EBS volume type "{current}" in Terraform configuration.',
            code="unsupported_volume_type",
        )

    if current == proposed:
        return TypeAttributeChange(
            original_value=current,
            proposed_value=proposed,
            modified_content=block.file.content,
            unified_diff="",
            change_type="no_op",
        )

    if current != expected_current:
        raise HclResourceEditorError(
            f'Expected type "{expected_current}" but found "{current}".',
            code="unexpected_volume_type",
        )

    original_line = type_match.group(0)
    new_type_line = original_line.replace(f'"{current}"', f'"{proposed}"')
    new_block = (
        block.block_text[: type_match.start()]
        + new_type_line
        + block.block_text[type_match.end() :]
    )
    modified_content = (
        block.file.content[: block.start]
        + new_block
        + block.file.content[block.end :]
    )
    diff = "\n".join(
        difflib.unified_diff(
            block.file.content.splitlines(),
            modified_content.splitlines(),
            fromfile=block.file.relative_path,
            tofile=block.file.relative_path,
            lineterm="",
        )
    )
    return TypeAttributeChange(
        original_value=current,
        proposed_value=proposed,
        modified_content=modified_content,
        unified_diff=diff,
        change_type="attribute_update",
    )


def _find_block_end(content: str, open_brace_index: int) -> int:
    depth = 0
    i = open_brace_index
    while i < len(content):
        char = content[i]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise HclResourceEditorError(
        "Malformed Terraform resource block: unclosed brace.",
        code="malformed_resource_block",
    )
