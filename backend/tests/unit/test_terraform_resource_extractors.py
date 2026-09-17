"""Tests for Terraform resource ID extractors."""
from __future__ import annotations

from app.services.terraform.resource_extractors import (
    CLOUD_TO_TF_TYPES,
    extract_aws_resource_id,
    extract_region,
)


class TestResourceExtractors:
    def test_ebs_volume_id(self):
        assert extract_aws_resource_id("aws_ebs_volume", {"id": "vol-0abc123"}) == "vol-0abc123"

    def test_ec2_instance_id(self):
        assert extract_aws_resource_id("aws_instance", {"id": "i-0123456789abcdef0"}) == "i-0123456789abcdef0"

    def test_s3_bucket_name(self):
        assert extract_aws_resource_id("aws_s3_bucket", {"bucket": "my-bucket"}) == "my-bucket"

    def test_unsupported_type_returns_none(self):
        assert extract_aws_resource_id("aws_vpc", {"id": "vpc-123"}) is None

    def test_invalid_id_ignored(self):
        assert extract_aws_resource_id("aws_ebs_volume", {"id": "not-a-volume"}) is None

    def test_region_from_availability_zone(self):
        assert extract_region("aws_ebs_volume", {"availability_zone": "us-east-1a"}) == "us-east-1"

    def test_cloud_to_tf_mapping(self):
        assert "aws_ebs_volume" in CLOUD_TO_TF_TYPES["ebs:volume"]
