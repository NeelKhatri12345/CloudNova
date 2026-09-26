"""Unit tests for EC2MetricsService."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.aws.exceptions import AWSPermissionError
from app.schemas.inventory import ResourceType
from app.services.ec2_metrics_service import EC2MetricsService

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7
_INSTANCE_ID = "i-0abc123"
_REGION = "us-east-1"
_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _mock_account():
    account = MagicMock()
    account.id = _ACCOUNT_DB_ID
    account.aws_account_id = _AWS_ACCOUNT_ID
    account.role_arn = f"arn:aws:iam::{_AWS_ACCOUNT_ID}:role/CloudNovaReader"
    account.is_active = True
    return account


def _mock_resource():
    resource = MagicMock()
    resource.resource_id = _INSTANCE_ID
    resource.resource_type = ResourceType.EC2_INSTANCE.value
    resource.region = _REGION
    return resource


def _raw_metrics_with_cpu():
    ts = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
    return [
        {
            "metric_name": "CPUUtilization",
            "statistic": "Average",
            "unit": "Percent",
            "datapoints": [{"Timestamp": ts, "Average": 42.0, "Unit": "Percent"}],
        },
        {
            "metric_name": "NetworkIn",
            "statistic": "Sum",
            "unit": "Bytes",
            "datapoints": [],
        },
        {
            "metric_name": "NetworkOut",
            "statistic": "Sum",
            "unit": "Bytes",
            "datapoints": [],
        },
        {
            "metric_name": "DiskReadOps",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [],
        },
        {
            "metric_name": "DiskWriteOps",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [],
        },
    ]


@pytest.fixture()
def service():
    svc = EC2MetricsService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    svc.inventory_repo = MagicMock()
    svc.inventory_repo.get_by_resource_id = AsyncMock(return_value=_mock_resource())
    return svc


class TestGetInstanceMetrics:
    @pytest.mark.asyncio
    async def test_normalizes_records(self, service):
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(return_value=_raw_metrics_with_cpu()),
        ):
            result = await service.get_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _INSTANCE_ID,
                _START,
                _END,
            )

        assert result.account_id == _ACCOUNT_DB_ID
        assert result.resource_id == _INSTANCE_ID
        assert result.region == _REGION
        assert len(result.records) == 1
        record = result.records[0]
        assert record.metric_name == "CPUUtilization"
        assert record.value == Decimal("42.0")
        assert record.unit == "Percent"
        assert record.statistic == "Average"
        assert result.metrics_with_data == ["CPUUtilization"]
        assert len(result.metrics_without_data) == 4

    @pytest.mark.asyncio
    async def test_missing_metrics_not_zero_filled(self, service):
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(return_value=_raw_metrics_with_cpu()),
        ):
            result = await service.get_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _INSTANCE_ID,
                _START,
                _END,
            )

        assert "NetworkIn" in result.metrics_without_data
        assert all(r.metric_name != "NetworkIn" for r in result.records)

    @pytest.mark.asyncio
    async def test_instance_not_in_inventory_raises_404(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await service.get_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _INSTANCE_ID,
                _START,
                _END,
            )

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_cloudwatch_permission_error_raises_502(self, service):
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(
                side_effect=AWSPermissionError(
                    "Access denied",
                    service="cloudwatch",
                    operation="get_metric_statistics",
                )
            ),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await service.get_instance_metrics(
                    _USER_ID,
                    _ACCOUNT_DB_ID,
                    _INSTANCE_ID,
                    _START,
                    _END,
                )

        assert exc_info.value.status_code == 502
        assert "CloudWatch API error" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_invalid_metric_name_raises_422(self, service):
        with pytest.raises(HTTPException) as exc_info:
            await service.get_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _INSTANCE_ID,
                _START,
                _END,
                metric_names=["CPUUtilization", "InvalidMetric"],
            )

        assert exc_info.value.status_code == 422

    @pytest.mark.asyncio
    async def test_bypasses_db_lookups_when_account_and_resource_provided(self, service):
        account = _mock_account()
        resource = _mock_resource()
        shared_fetcher = MagicMock()

        with patch(
            "app.services.ec2_metrics_service.run_cloudwatch_fetch",
            new=AsyncMock(return_value=_raw_metrics_with_cpu()),
        ) as mock_fetch:
            result = await service.get_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _INSTANCE_ID,
                _START,
                _END,
                account=account,
                resource=resource,
                shared_fetcher=shared_fetcher,
            )

        # Repositories should NOT be queried when objects are pre-resolved
        service.accounts_repo.get_by_id_for_user.assert_not_called()
        service.inventory_repo.get_by_resource_id.assert_not_called()
        assert result.resource_id == _INSTANCE_ID
        assert mock_fetch.call_args.kwargs.get("shared_fetcher") == shared_fetcher
