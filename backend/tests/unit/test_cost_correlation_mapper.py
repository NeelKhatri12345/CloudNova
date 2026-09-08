"""Unit tests for CE ↔ inventory correlation mapping helpers."""
from __future__ import annotations

import pytest

from app.services.cost_correlation_mapper import (
    correlation_bucket_key,
    cost_bucket_key,
    map_ce_service_to_inventory,
    normalize_ce_region,
    regions_match,
)


class TestCeServiceMapping:
    def test_maps_ec2_compute(self):
        assert map_ce_service_to_inventory("Amazon Elastic Compute Cloud - Compute") == "ec2"

    def test_maps_ec2_other(self):
        assert map_ce_service_to_inventory("EC2 - Other") == "ebs"
        assert map_ce_service_to_inventory("EC2-Other") == "ebs"
        assert map_ce_service_to_inventory("Amazon EC2 - Other") == "ebs"
        assert map_ce_service_to_inventory("Amazon Elastic Block Store") == "ebs"

    def test_maps_s3(self):
        assert map_ce_service_to_inventory("Amazon Simple Storage Service") == "s3"
        assert map_ce_service_to_inventory("Amazon S3") == "s3"

    def test_maps_cloudfront(self):
        assert map_ce_service_to_inventory("Amazon CloudFront") == "cloudfront"

    def test_unknown_service_returns_none(self):
        assert map_ce_service_to_inventory("Some Unknown Service") is None


class TestRegionNormalization:
    def test_global_ce_region_for_cloudfront(self):
        assert normalize_ce_region("", "cloudfront") == "global"
        assert cost_bucket_key("cloudfront", "") == ("cloudfront", "global")

    def test_global_ce_region_for_s3(self):
        assert normalize_ce_region("", "s3") == "global"
        assert normalize_ce_region("NoRegion", "s3") == "global"
        assert cost_bucket_key("s3", "") == ("s3", "global")
        assert cost_bucket_key("s3", "NoRegion") == ("s3", "global")

    def test_regional_ce_region_for_ec2(self):
        assert normalize_ce_region("us-east-1", "ec2") == "us-east-1"
        assert cost_bucket_key("ec2", "us-east-1") == ("ec2", "us-east-1")

    def test_regional_ce_region_for_s3(self):
        assert normalize_ce_region("us-east-1", "s3") == "us-east-1"
        assert cost_bucket_key("s3", "us-east-1") == ("s3", "us-east-1")

    def test_inventory_global_region(self):
        assert correlation_bucket_key("route53", "global") == ("route53", "global")

    def test_regions_match_global_cloudfront(self):
        assert regions_match("", "global", "cloudfront") is True
        assert regions_match("NoRegion", "global", "cloudfront") is True

    def test_regions_match_global_s3_with_regional_inventory(self):
        assert regions_match("", "us-east-1", "s3") is True
        assert regions_match("NoRegion", "us-east-1", "s3") is True
        assert regions_match("global", "us-east-1", "s3") is True

    def test_regions_match_regional_s3(self):
        assert regions_match("us-east-1", "us-east-1", "s3") is True
        assert regions_match("us-east-1", "us-west-2", "s3") is False

    def test_regions_match_regional(self):
        assert regions_match("us-west-2", "us-west-2", "ec2") is True
        assert regions_match("us-west-2", "us-east-1", "ec2") is False

    def test_regions_do_not_match_regional_cost_to_global_resource(self):
        assert regions_match("us-east-1", "global", "ec2") is False
