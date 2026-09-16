"""Focused unit tests for S3Collector lifecycle metadata."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.integrations.aws.collectors.s3 import S3Collector
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.schemas.inventory import ResourceType

_ROLE_ARN = "arn:aws:iam::123456789012:role/CloudNova"
_NOW = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


def _make_collector() -> S3Collector:
    factory = MagicMock()
    return S3Collector(
        factory,
        assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        session_config=AWSSessionConfig(region_name="us-east-1"),
    )


def _mock_client(*, lifecycle_response=None, lifecycle_error=None):
    mock_client = MagicMock()
    mock_client.list_buckets.return_value = {
        "Buckets": [{"Name": "my-bucket", "CreationDate": _NOW}]
    }
    mock_client.get_bucket_location.return_value = {"LocationConstraint": "us-west-2"}
    mock_client.get_bucket_tagging.return_value = {
        "TagSet": [{"Key": "env", "Value": "prod"}]
    }
    if lifecycle_error is not None:
        mock_client.get_bucket_lifecycle_configuration.side_effect = lifecycle_error
    else:
        mock_client.get_bucket_lifecycle_configuration.return_value = lifecycle_response
    return mock_client


class TestS3CollectorLifecycle:
    def test_bucket_with_lifecycle_rules(self):
        collector = _make_collector()
        mock_client = _mock_client(
            lifecycle_response={
                "Rules": [
                    {"ID": "expire-old", "Status": "Enabled"},
                    {"ID": "transition-ia", "Status": "Enabled"},
                ]
            }
        )
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        extra = resources[0].extra
        assert extra["has_lifecycle_rules"] is True
        assert extra["lifecycle_rule_count"] == 2
        assert extra["lifecycle_status"] == "configured"

    def test_no_such_lifecycle_configuration(self):
        collector = _make_collector()
        mock_client = _mock_client(
            lifecycle_error=ClientError(
                {
                    "Error": {
                        "Code": "NoSuchLifecycleConfiguration",
                        "Message": "NoSuchLifecycleConfiguration",
                    }
                },
                "GetBucketLifecycleConfiguration",
            )
        )
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        extra = resources[0].extra
        assert extra["has_lifecycle_rules"] is False
        assert extra["lifecycle_rule_count"] == 0
        assert extra["lifecycle_status"] == "none"

    def test_lifecycle_metadata_unavailable_on_permission_error(self):
        collector = _make_collector()
        mock_client = _mock_client(
            lifecycle_error=ClientError(
                {"Error": {"Code": "AccessDenied", "Message": "Access Denied"}},
                "GetBucketLifecycleConfiguration",
            )
        )
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        assert len(resources) == 1
        assert resources[0].extra == {"lifecycle_metadata_status": "unavailable"}

    def test_existing_bucket_fields_remain_intact(self):
        collector = _make_collector()
        mock_client = _mock_client(lifecycle_response={"Rules": []})
        with patch.object(collector, "_get_client", return_value=mock_client):
            resources = collector.collect("us-east-1")

        r = resources[0]
        assert r.resource_id == "my-bucket"
        assert r.resource_type == ResourceType.S3_BUCKET
        assert r.region == "us-west-2"
        assert r.status == "available"
        assert r.tags == {"env": "prod"}
        assert r.arn == "arn:aws:s3:::my-bucket"
        assert r.created_at == _NOW
        mock_client.get_bucket_lifecycle_configuration.assert_called_once_with(
            Bucket="my-bucket",
        )
