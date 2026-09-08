"""Unit tests for CloudWatchIntegration."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import AWSPermissionError
from app.integrations.aws.services.cloudwatch import CloudWatchIntegration

_INSTANCE_ID = "i-0abc123"
_REGION = "us-east-1"
_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _make_integration() -> CloudWatchIntegration:
    factory = MagicMock()
    return CloudWatchIntegration(
        factory,
        assume_role_config=AWSAssumeRoleConfig(role_arn="arn:aws:iam::123:role/R"),
        session_config=AWSSessionConfig(region_name=_REGION),
    )


class TestGetEc2MetricStatistics:
    def test_returns_sorted_datapoints(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {
            "Datapoints": [
                {
                    "Timestamp": datetime(2026, 7, 1, 0, 5, tzinfo=timezone.utc),
                    "Average": 12.5,
                    "Unit": "Percent",
                },
                {
                    "Timestamp": datetime(2026, 7, 1, 0, 0, tzinfo=timezone.utc),
                    "Average": 10.0,
                    "Unit": "Percent",
                },
            ]
        }

        with patch.object(integration, "_get_client", return_value=mock_client):
            points = integration.get_ec2_metric_statistics(
                instance_id=_INSTANCE_ID,
                metric_name="CPUUtilization",
                start_time=_START,
                end_time=_END,
                region_name=_REGION,
            )

        assert len(points) == 2
        assert points[0]["Average"] == 10.0
        call_kwargs = mock_client.get_metric_statistics.call_args.kwargs
        assert call_kwargs["Namespace"] == "AWS/EC2"
        assert call_kwargs["MetricName"] == "CPUUtilization"
        assert call_kwargs["Period"] == 1800  # 30-min period for 7-day window (336 datapoints <= 1440 limit)
        assert call_kwargs["Statistics"] == ["Average"]
        assert call_kwargs["Dimensions"] == [
            {"Name": "InstanceId", "Value": _INSTANCE_ID}
        ]

    def test_empty_datapoints_not_zero_filled(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client):
            points = integration.get_ec2_metric_statistics(
                instance_id=_INSTANCE_ID,
                metric_name="DiskReadOps",
                start_time=_START,
                end_time=_END,
                region_name=_REGION,
            )

        assert points == []

    def test_uses_regional_cloudwatch_client(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client) as get_client:
            integration.get_ec2_metric_statistics(
                instance_id=_INSTANCE_ID,
                metric_name="NetworkIn",
                start_time=_START,
                end_time=_END,
                region_name="eu-west-1",
            )

        get_client.assert_called_once_with("cloudwatch", region_name="eu-west-1")

    def test_permission_error_propagates(self):
        integration = _make_integration()
        mock_client = MagicMock()
        error_response = {
            "Error": {"Code": "AccessDenied", "Message": "not authorized"},
            "ResponseMetadata": {"HTTPStatusCode": 403},
        }
        from botocore.exceptions import ClientError

        mock_client.get_metric_statistics.side_effect = ClientError(
            error_response, "GetMetricStatistics"
        )
        integration.client_factory.handle_client_error.side_effect = AWSPermissionError(
            "denied",
            service="cloudwatch",
            operation="get_metric_statistics",
        )

        with patch.object(integration, "_get_client", return_value=mock_client):
            with pytest.raises(AWSPermissionError):
                integration.get_ec2_metric_statistics(
                    instance_id=_INSTANCE_ID,
                    metric_name="CPUUtilization",
                    start_time=_START,
                    end_time=_END,
                    region_name=_REGION,
                )


class TestGetEc2InstanceMetrics:
    def test_returns_all_five_metrics(self):
        integration = _make_integration()
        integration.get_ec2_metric_statistics = MagicMock(return_value=[])

        results = integration.get_ec2_instance_metrics(
            instance_id=_INSTANCE_ID,
            region_name=_REGION,
            start_time=_START,
            end_time=_END,
        )

        assert len(results) == 5
        assert {r["metric_name"] for r in results} == {
            "CPUUtilization",
            "NetworkIn",
            "NetworkOut",
            "DiskReadOps",
            "DiskWriteOps",
        }
        assert all(r["datapoints"] == [] for r in results)

    def test_parse_datapoint_value_returns_none_when_missing(self):
        assert CloudWatchIntegration.parse_datapoint_value({}, "Average") is None

    def test_parse_datapoint_value_returns_decimal(self):
        value = CloudWatchIntegration.parse_datapoint_value(
            {"Sum": "1234.5"}, "Sum"
        )
        assert value == Decimal("1234.5")


class TestGetRdsDbInstanceMetrics:
    _DB_ID = "my-db-instance"
    _REGION = "eu-west-1"

    def test_uses_db_instance_identifier_dimension(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client):
            integration.get_rds_db_instance_metrics(
                db_instance_identifier=self._DB_ID,
                region_name=self._REGION,
                start_time=_START,
                end_time=_END,
                metric_names=["CPUUtilization"],
            )

        call_kwargs = mock_client.get_metric_statistics.call_args.kwargs
        assert call_kwargs["Namespace"] == "AWS/RDS"
        assert call_kwargs["Dimensions"] == [
            {"Name": "DBInstanceIdentifier", "Value": self._DB_ID}
        ]

    def test_returns_all_five_rds_metrics(self):
        integration = _make_integration()
        integration.get_rds_metric_statistics = MagicMock(return_value=[])

        results = integration.get_rds_db_instance_metrics(
            db_instance_identifier=self._DB_ID,
            region_name=_REGION,
            start_time=_START,
            end_time=_END,
        )

        assert len(results) == 5
        assert {r["metric_name"] for r in results} == {
            "CPUUtilization",
            "DatabaseConnections",
            "FreeableMemory",
            "ReadIOPS",
            "WriteIOPS",
        }


class TestGetRdsDbClusterMetrics:
    _CLUSTER_ID = "my-aurora-cluster"

    def test_uses_db_cluster_identifier_dimension(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client) as get_client:
            integration.get_rds_db_cluster_metrics(
                db_cluster_identifier=self._CLUSTER_ID,
                region_name="ap-southeast-1",
                start_time=_START,
                end_time=_END,
                metric_names=["DatabaseConnections"],
            )

        call_kwargs = mock_client.get_metric_statistics.call_args.kwargs
        assert call_kwargs["Namespace"] == "AWS/RDS"
        assert call_kwargs["Dimensions"] == [
            {"Name": "DBClusterIdentifier", "Value": self._CLUSTER_ID}
        ]
        get_client.assert_called_once_with("cloudwatch", region_name="ap-southeast-1")

    def test_empty_datapoints_not_zero_filled(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client):
            results = integration.get_rds_db_cluster_metrics(
                db_cluster_identifier=self._CLUSTER_ID,
                region_name=_REGION,
                start_time=_START,
                end_time=_END,
            )

        assert all(r["datapoints"] == [] for r in results)


class TestGetLambdaFunctionMetrics:
    _FUNCTION_NAME = "my-function"

    def test_uses_function_name_dimension(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client):
            integration.get_lambda_function_metrics(
                function_name=self._FUNCTION_NAME,
                region_name="us-west-2",
                start_time=_START,
                end_time=_END,
                metric_names=["Invocations"],
            )

        call_kwargs = mock_client.get_metric_statistics.call_args.kwargs
        assert call_kwargs["Namespace"] == "AWS/Lambda"
        assert call_kwargs["Dimensions"] == [
            {"Name": "FunctionName", "Value": self._FUNCTION_NAME}
        ]
        assert call_kwargs["Statistics"] == ["Sum"]

    def test_returns_all_five_lambda_metrics(self):
        integration = _make_integration()
        integration.get_lambda_metric_statistics = MagicMock(return_value=[])

        results = integration.get_lambda_function_metrics(
            function_name=self._FUNCTION_NAME,
            region_name=_REGION,
            start_time=_START,
            end_time=_END,
        )

        assert len(results) == 5
        assert {r["metric_name"] for r in results} == {
            "Invocations",
            "Errors",
            "Duration",
            "Throttles",
            "ConcurrentExecutions",
        }
        concurrent = next(r for r in results if r["metric_name"] == "ConcurrentExecutions")
        assert concurrent["statistic"] == "Maximum"

    def test_uses_regional_cloudwatch_client(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client) as get_client:
            integration.get_lambda_metric_statistics(
                function_name=self._FUNCTION_NAME,
                metric_name="Duration",
                start_time=_START,
                end_time=_END,
                region_name="eu-central-1",
            )

        get_client.assert_called_once_with("cloudwatch", region_name="eu-central-1")


class TestGetEbsVolumeMetrics:
    _VOLUME_ID = "vol-0abc123"

    def test_uses_volume_id_dimension(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client):
            integration.get_ebs_volume_metrics(
                volume_id=self._VOLUME_ID,
                region_name="us-west-2",
                start_time=_START,
                end_time=_END,
                metric_names=["VolumeReadOps"],
            )

        call_kwargs = mock_client.get_metric_statistics.call_args.kwargs
        assert call_kwargs["Namespace"] == "AWS/EBS"
        assert call_kwargs["Dimensions"] == [
            {"Name": "VolumeId", "Value": self._VOLUME_ID}
        ]
        assert call_kwargs["Statistics"] == ["Sum"]

    def test_returns_all_four_ebs_metrics(self):
        integration = _make_integration()
        integration.get_ebs_metric_statistics = MagicMock(return_value=[])

        results = integration.get_ebs_volume_metrics(
            volume_id=self._VOLUME_ID,
            region_name=_REGION,
            start_time=_START,
            end_time=_END,
        )

        assert len(results) == 4
        assert {r["metric_name"] for r in results} == {
            "VolumeReadOps",
            "VolumeWriteOps",
            "VolumeReadBytes",
            "VolumeWriteBytes",
        }
        assert all(r["statistic"] == "Sum" for r in results)

    def test_empty_datapoints_not_zero_filled(self):
        integration = _make_integration()
        mock_client = MagicMock()
        mock_client.get_metric_statistics.return_value = {"Datapoints": []}

        with patch.object(integration, "_get_client", return_value=mock_client) as get_client:
            results = integration.get_ebs_volume_metrics(
                volume_id=self._VOLUME_ID,
                region_name="ap-northeast-1",
                start_time=_START,
                end_time=_END,
            )

        get_client.assert_called_with("cloudwatch", region_name="ap-northeast-1")
        assert all(r["datapoints"] == [] for r in results)


class TestCalculateOptimalPeriod:
    """Validate dynamic CloudWatch period calculation ensuring <= 1440 datapoints."""

    def test_five_days_or_less_uses_300s_period(self):
        # 1 hour window -> 300s period (12 datapoints)
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_1h = datetime(2026, 7, 1, 1, 0, 0, tzinfo=timezone.utc)
        assert CloudWatchIntegration.calculate_optimal_period(start, end_1h) == 300

        # 1 day window -> 300s period (288 datapoints)
        end_1d = datetime(2026, 7, 2, 0, 0, 0, tzinfo=timezone.utc)
        assert CloudWatchIntegration.calculate_optimal_period(start, end_1d) == 300

        # Exactly 5 days -> 300s period (1440 datapoints)
        end_5d = datetime(2026, 7, 6, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_5d)
        assert period == 300
        datapoints = (end_5d - start).total_seconds() / period
        assert datapoints <= 1440

    def test_seven_day_window_uses_1800s_period(self):
        # 7-day default window: 604,800s / 1800s = 336 datapoints (no longer 2016!)
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_7d = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_7d)
        assert period == 1800
        datapoints = (end_7d - start).total_seconds() / period
        assert datapoints == 336
        assert datapoints <= 1440

    def test_thirty_days_uses_1800s_period(self):
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_30d = datetime(2026, 7, 31, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_30d)
        assert period == 1800
        datapoints = (end_30d - start).total_seconds() / period
        assert datapoints <= 1440

    def test_thirty_to_sixty_days_uses_3600s_period(self):
        # 45 days -> 3600s (1080 datapoints)
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_45d = datetime(2026, 8, 15, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_45d)
        assert period == 3600
        assert (end_45d - start).total_seconds() / period <= 1440

        # Exactly 60 days -> 3600s (1440 datapoints)
        end_60d = datetime(2026, 8, 30, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_60d)
        assert period == 3600
        assert (end_60d - start).total_seconds() / period <= 1440

    def test_over_sixty_days_uses_7200s_period(self):
        # 90 days -> 7200s (1080 datapoints)
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_90d = datetime(2026, 9, 29, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_90d)
        assert period == 7200
        assert (end_90d - start).total_seconds() / period <= 1440

    def test_very_large_window_dynamically_scales_to_guarantee_1440_limit(self):
        # 365 days -> period must scale up so datapoints <= 1440
        start = datetime(2025, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_365d = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        period = CloudWatchIntegration.calculate_optimal_period(start, end_365d)
        datapoints = (end_365d - start).total_seconds() / period
        assert datapoints <= 1440
        assert period % 60 == 0

    def test_custom_period_respected_if_under_limit(self):
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_1h = datetime(2026, 7, 1, 1, 0, 0, tzinfo=timezone.utc)
        # 60s period for 1h gives 60 datapoints <= 1440 -> respected
        assert CloudWatchIntegration.calculate_optimal_period(start, end_1h, requested_period=60) == 60

    def test_custom_period_adjusted_if_exceeding_limit(self):
        start = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_7d = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)
        # 60s period for 7 days would give 10080 datapoints > 1440 -> scaled up
        period = CloudWatchIntegration.calculate_optimal_period(start, end_7d, requested_period=60)
        assert (end_7d - start).total_seconds() / period <= 1440
        assert period % 60 == 0
