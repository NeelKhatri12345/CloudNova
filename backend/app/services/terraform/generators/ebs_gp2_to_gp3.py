"""
Terraform change generator for ebs_gp2_to_gp3.
"""
from __future__ import annotations

from app.services.terraform.address_parser import ParsedTerraformAddress, parse_terraform_address
from app.services.terraform.hcl_resource_editor import (
    HclResourceEditorError,
    change_ebs_volume_type,
    locate_resource_block,
)
from app.services.terraform.source_provider import TerraformSourceFile

RULE_ID = "ebs_gp2_to_gp3"
TF_RESOURCE_TYPE = "aws_ebs_volume"
EXPECTED_CURRENT = "gp2"
PROPOSED = "gp3"
CHANGED_ATTRIBUTE = "type"


def generate_ebs_gp2_to_gp3_change(
    *,
    terraform_address: str,
    source_files: list[TerraformSourceFile],
) -> dict:
    """
    Generate a minimal type attribute change for a Terraform-managed EBS volume.

    Returns a dict suitable for TerraformChangeResult construction.
    """
    parsed = parse_terraform_address(
        terraform_address,
        expected_resource_type=TF_RESOURCE_TYPE,
    )
    if parsed.resource_type != TF_RESOURCE_TYPE:
        raise HclResourceEditorError(
            f'Address resolves to "{parsed.resource_type}", expected "{TF_RESOURCE_TYPE}".',
            code="wrong_terraform_resource_type",
        )

    block = locate_resource_block(
        source_files,
        parsed.resource_type,
        parsed.resource_name,
    )
    change = change_ebs_volume_type(
        block,
        expected_current=EXPECTED_CURRENT,
        proposed=PROPOSED,
    )

    result: dict = {
        "change_type": change.change_type,
        "changed_attributes": [CHANGED_ATTRIBUTE] if change.change_type != "no_op" else [],
        "original_value": change.original_value,
        "proposed_value": change.proposed_value,
        "unified_diff": change.unified_diff or None,
        "source_file_path": block.file.relative_path,
        "terraform_address": parsed.full_address,
        "terraform_resource_type": parsed.resource_type,
    }
    if change.change_type == "attribute_update":
        result["patched_file_relative_path"] = block.file.relative_path
        result["patched_file_content"] = change.modified_content
    return result
