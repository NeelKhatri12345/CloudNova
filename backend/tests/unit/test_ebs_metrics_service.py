"""Unit tests for EBSMetricsService."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.aws.exceptions import AWSPermissionError
from app.schemas.inventory import ResourceType
from app.services.ebs_metrics_service import EBSMetricsService

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7
_VOLUME_ID = "vol-0abc123"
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
    resource.resource_id = _VOLUME_ID
    resource.resource_type = ResourceType.EBS_VOLUME.value
    resource.region = _REGION
    return resource


def _raw_ebs_metrics():
    ts = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
    return [
        {
            "metric_name": "VolumeReadOps",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [{"Timestamp": ts, "Sum": 100.0, "Unit": "Count"}],
        },
        {
            "metric_name": "VolumeWriteOps",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [],
        },
        {
            "metric_name": "VolumeReadBytes",
            "statistic": "Sum",
            "unit": "Bytes",
            "datapoints": [],
        },
        {
            "metric_name": "VolumeWriteBytes",
            "statistic": "Sum",
            "unit": "Bytes",
            "datapoints": [],
        },
    ]


@pytest.fixture()
def service():
    svc = EBSMetricsService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    svc.inventory_repo = MagicMock()
    svc.inventory_repo.get_by_resource_id = AsyncMock(return_value=_mock_resource())
    return svc


class TestGetVolumeMetrics:
    @pytest.mark.asyncio
    async def test_normalizes_ebs_metrics(self, service):
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(return_value=_raw_ebs_metrics()),
        ):
            result = await service.get_volume_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _VOLUME_ID,
                _START,
                _END,
            )

        assert result.resource_type == ResourceType.EBS_VOLUME.value
        assert result.resource_id == _VOLUME_ID
        assert len(result.records) == 1
        assert result.records[0].metric_name == "VolumeReadOps"
        assert result.records[0].value == Decimal("100.0")
        assert len(result.metrics_without_data) == 3

    @pytest.mark.asyncio
    async def test_volume_not_found_raises_404(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await service.get_volume_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _VOLUME_ID,
                _START,
                _END,
            )

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_cloudwatch_error_raises_502(self, service):
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(
                side_effect=AWSPermissionError(
                    "denied",
                    service="cloudwatch",
                    operation="get_metric_statistics",
                )
            ),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await service.get_volume_metrics(
                    _USER_ID,
                    _ACCOUNT_DB_ID,
                    _VOLUME_ID,
                    _START,
                    _END,
                )

        assert exc_info.value.status_code == 502

    @pytest.mark.asyncio
    async def test_invalid_metric_raises_422(self, service):
        with pytest.raises(HTTPException) as exc_info:
            await service.get_volume_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _VOLUME_ID,
                _START,
                _END,
                metric_names=["NotARealMetric"],
            )

        assert exc_info.value.status_code == 422

    @pytest.mark.asyncio
    async def test_bypasses_db_lookups_when_account_and_resource_provided(self, service):
        account = _mock_account()
        resource = _mock_resource()
        shared_fetcher = MagicMock()

        with patch(
            "app.services.ebs_metrics_service.run_cloudwatch_fetch",
            new=AsyncMock(return_value=_raw_ebs_metrics()),
        ) as mock_fetch:
            result = await service.get_volume_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _VOLUME_ID,
                _START,
                _END,
                account=account,
                resource=resource,
                shared_fetcher=shared_fetcher,
            )

        service.accounts_repo.get_by_id_for_user.assert_not_called()
        service.inventory_repo.get_by_resource_id.assert_not_called()
        assert result.resource_id == _VOLUME_ID
        assert mock_fetch.call_args.kwargs.get("shared_fetcher") == shared_fetcher
