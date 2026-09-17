"""Tests for Terraform state parsing and address preservation."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.terraform.address import build_terraform_address
from app.services.terraform.state_parser import detect_duplicate_aws_ids, parse_terraform_state

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "terraform"


def _load(name: str) -> dict:
    return json.loads((_FIXTURES / name).read_text(encoding="utf-8"))


class TestTerraformAddress:
    def test_root_resource(self):
        assert build_terraform_address(
            module="", resource_type="aws_instance", name="web",
        ) == "aws_instance.web"

    def test_module_resource(self):
        assert build_terraform_address(
            module="module.storage",
            resource_type="aws_ebs_volume",
            name="database",
        ) == "module.storage.aws_ebs_volume.database"

    def test_indexed_string(self):
        assert build_terraform_address(
            module='module.storage["prod"]',
            resource_type="aws_ebs_volume",
            name="data",
            index_key="prod",
        ) == 'module.storage["prod"].aws_ebs_volume.data["prod"]'

    def test_indexed_numeric(self):
        assert build_terraform_address(
            module="module.compute",
            resource_type="aws_instance",
            name="web",
            index_key=0,
        ) == "module.compute.aws_instance.web[0]"


class TestTerraformStateParser:
    def test_parses_module_ebs_volume(self):
        state = _load("state_v4_ebs_module.json")
        entries = parse_terraform_state(state)
        assert len(entries) == 1
        entry = entries[0]
        assert entry.terraform_address == "module.storage.aws_ebs_volume.database"
        assert entry.aws_resource_id == "vol-0abc123"
        assert entry.terraform_resource_type == "aws_ebs_volume"
        assert entry.cloud_resource_type == "ebs:volume"
        assert entry.region == "us-east-1"

    def test_preserves_indexed_addresses(self):
        state = _load("state_v4_indexed.json")
        entries = parse_terraform_state(state)
        addresses = {e.terraform_address for e in entries}
        assert 'module.storage["prod"].aws_ebs_volume.data["prod"]' in addresses
        assert "module.compute.aws_instance.web[0]" in addresses
        assert "aws_s3_bucket.logs" in addresses

    def test_extracts_ec2_instance_id(self):
        state = _load("state_v4_indexed.json")
        entries = parse_terraform_state(state)
        instance = next(e for e in entries if e.terraform_resource_type == "aws_instance")
        assert instance.aws_resource_id == "i-0123456789abcdef0"
        assert instance.cloud_resource_type == "ec2:instance"

    def test_extracts_s3_bucket_name(self):
        state = _load("state_v4_indexed.json")
        entries = parse_terraform_state(state)
        bucket = next(e for e in entries if e.terraform_resource_type == "aws_s3_bucket")
        assert bucket.aws_resource_id == "my-logs-bucket"
        assert bucket.cloud_resource_type == "s3:bucket"

    def test_detects_duplicate_aws_ids(self):
        state = _load("state_v4_ebs_module.json")
        entries = parse_terraform_state(state)
        entries.append(entries[0])
        duplicates = detect_duplicate_aws_ids(entries)
        assert duplicates["vol-0abc123"] == 2

    def test_unsupported_version_raises(self):
        with pytest.raises(ValueError, match="Unsupported Terraform state version"):
            parse_terraform_state({"version": 2})
