"""Tests for isolated Terraform plan workspace helpers."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services.terraform.plan_workspace import (
    build_workspace_file_map,
    temporary_terraform_workspace,
    validate_relative_terraform_path,
)
from app.services.terraform.source_provider import TerraformSourceError, TerraformSourceFile


def test_path_traversal_rejected():
    with pytest.raises(TerraformSourceError):
        validate_relative_terraform_path("../secret.tf")
    with pytest.raises(TerraformSourceError):
        validate_relative_terraform_path("foo/../../etc/passwd")


def test_workspace_cleanup_after_success():
    path_holder: list[Path] = []
    with temporary_terraform_workspace({"main.tf": 'resource "x" "y" {}'}) as workspace:
        path_holder.append(workspace)
        assert workspace.is_dir()
    assert not path_holder[0].exists()


def test_original_source_unchanged(tmp_path: Path):
    source = tmp_path / "volume_gp2.tf"
    original = 'resource "aws_ebs_volume" "example" { type = "gp2" }\n'
    source.write_text(original, encoding="utf-8")

    files = build_workspace_file_map(
        [TerraformSourceFile(relative_path="volume_gp2.tf", content=original)],
        patched_relative_path="volume_gp2.tf",
        patched_content='resource "aws_ebs_volume" "example" { type = "gp3" }\n',
    )
    with temporary_terraform_workspace(files) as workspace:
        patched = (workspace / "volume_gp2.tf").read_text(encoding="utf-8")
        assert "gp3" in patched

    assert source.read_text(encoding="utf-8") == original


def test_unsafe_symlink_not_written_to_workspace(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    target = tmp_path / "outside.tf"
    target.write_text("secret", encoding="utf-8")
    link = root / "link.tf"
    try:
        os.symlink(target, link)
    except OSError:
        pytest.skip("Symlinks not supported on this platform")

    files = build_workspace_file_map(
        [TerraformSourceFile(relative_path="main.tf", content="ok")],
    )
    with temporary_terraform_workspace(files) as workspace:
        assert (workspace / "main.tf").read_text(encoding="utf-8") == "ok"
        assert not (workspace / "link.tf").exists()
