"""Tests for HCL resource block editing."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.services.terraform.generators.ebs_gp2_to_gp3 import generate_ebs_gp2_to_gp3_change
from app.services.terraform.hcl_resource_editor import HclResourceEditorError
from app.services.terraform.source_provider import TerraformSourceFile

_HCL = Path(__file__).resolve().parents[1] / "fixtures" / "terraform" / "hcl"


def _file(name: str) -> TerraformSourceFile:
    path = _HCL / name
    return TerraformSourceFile(
        relative_path=name.replace("\\", "/"),
        content=path.read_text(encoding="utf-8"),
    )


class TestEbsGp2ToGp3Generator:
    def test_generates_gp3_change(self):
        result = generate_ebs_gp2_to_gp3_change(
            terraform_address="aws_ebs_volume.example",
            source_files=[_file("volume_gp2.tf")],
        )
        assert result["change_type"] == "attribute_update"
        assert result["original_value"] == "gp2"
        assert result["proposed_value"] == "gp3"
        assert result["changed_attributes"] == ["type"]
        assert result["terraform_address"] == "aws_ebs_volume.example"
        assert '-  type              = "gp2"' in result["unified_diff"]
        assert '+  type              = "gp3"' in result["unified_diff"]

    def test_module_address(self):
        result = generate_ebs_gp2_to_gp3_change(
            terraform_address="module.storage.aws_ebs_volume.database",
            source_files=[_file("modules/storage/main.tf")],
        )
        assert result["change_type"] == "attribute_update"
        assert result["terraform_address"] == "module.storage.aws_ebs_volume.database"
        assert result["source_file_path"] == "modules/storage/main.tf"

    def test_preserves_unrelated_attributes(self):
        result = generate_ebs_gp2_to_gp3_change(
            terraform_address="module.storage.aws_ebs_volume.database",
            source_files=[_file("modules/storage/main.tf")],
        )
        diff = result["unified_diff"] or ""
        changed_lines = [
            line for line in diff.splitlines()
            if (line.startswith("+") and not line.startswith("+++"))
            or (line.startswith("-") and not line.startswith("---"))
        ]
        assert len(changed_lines) == 2
        assert all("type" in line for line in changed_lines)

    def test_already_gp3_no_op(self):
        result = generate_ebs_gp2_to_gp3_change(
            terraform_address="aws_ebs_volume.already_gp3",
            source_files=[_file("volume_gp3.tf")],
        )
        assert result["change_type"] == "no_op"
        assert result["original_value"] == "gp3"
        assert result["proposed_value"] == "gp3"
        assert result["unified_diff"] is None

    def test_unsupported_type_rejected(self):
        with pytest.raises(HclResourceEditorError) as exc:
            generate_ebs_gp2_to_gp3_change(
                terraform_address="aws_ebs_volume.io1_vol",
                source_files=[_file("volume_io1.tf")],
            )
        assert exc.value.code == "unexpected_volume_type"

    def test_missing_block_rejected(self):
        with pytest.raises(HclResourceEditorError) as exc:
            generate_ebs_gp2_to_gp3_change(
                terraform_address="aws_ebs_volume.missing",
                source_files=[_file("volume_gp2.tf")],
            )
        assert exc.value.code == "resource_block_not_found"
