"""Tests for Terraform address parsing."""
from __future__ import annotations

import pytest

from app.services.terraform.address_parser import parse_terraform_address


class TestParseTerraformAddress:
    def test_root_address(self):
        parsed = parse_terraform_address(
            "aws_ebs_volume.example",
            expected_resource_type="aws_ebs_volume",
        )
        assert parsed.module_prefix == ""
        assert parsed.resource_name == "example"
        assert parsed.index_key is None

    def test_module_address(self):
        parsed = parse_terraform_address(
            "module.storage.aws_ebs_volume.database",
            expected_resource_type="aws_ebs_volume",
        )
        assert parsed.module_prefix == "module.storage"
        assert parsed.resource_name == "database"

    def test_indexed_numeric_address(self):
        parsed = parse_terraform_address(
            "module.compute.aws_ebs_volume.web[0]",
            expected_resource_type="aws_ebs_volume",
        )
        assert parsed.module_prefix == "module.compute"
        assert parsed.resource_name == "web"
        assert parsed.index_key == 0

    def test_indexed_string_address(self):
        parsed = parse_terraform_address(
            'module.storage["prod"].aws_ebs_volume.data["prod"]',
            expected_resource_type="aws_ebs_volume",
        )
        assert parsed.module_prefix == 'module.storage["prod"]'
        assert parsed.resource_name == "data"
        assert parsed.index_key == "prod"
