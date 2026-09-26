"""Unit tests for LambdaMetricsService."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.aws.exceptions import AWSPermissionError
from app.schemas.inventory import ResourceType
from app.services.lambda_metrics_service import LambdaMetricsService

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7
_FUNCTION_NAME = "my-function"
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
    resource.resource_id = _FUNCTION_NAME
    resource.resource_type = ResourceType.LAMBDA_FUNCTION.value
    resource.region = _REGION
    return resource


def _raw_lambda_metrics():
    ts = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
    return [
        {
            "metric_name": "Invocations",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [{"Timestamp": ts, "Sum": 42.0, "Unit": "Count"}],
        },
        {
            "metric_name": "Errors",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [],
        },
        {
            "metric_name": "Duration",
            "statistic": "Average",
            "unit": "Milliseconds",
            "datapoints": [],
        },
        {
            "metric_name": "Throttles",
            "statistic": "Sum",
            "unit": "Count",
            "datapoints": [],
        },
        {
            "metric_name": "ConcurrentExecutions",
            "statistic": "Maximum",
            "unit": "Count",
            "datapoints": [],
        },
    ]


@pytest.fixture()
def service():
    svc = LambdaMetricsService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    svc.inventory_repo = MagicMock()
    svc.inventory_repo.get_by_resource_id = AsyncMock(return_value=_mock_resource())
    return svc


class TestGetFunctionMetrics:
    @pytest.mark.asyncio
    async def test_normalizes_lambda_metrics(self, service):
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(return_value=_raw_lambda_metrics()),
        ):
            result = await service.get_function_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _FUNCTION_NAME,
                _START,
                _END,
            )

        assert result.resource_type == ResourceType.LAMBDA_FUNCTION.value
        assert result.resource_id == _FUNCTION_NAME
        assert len(result.records) == 1
        assert result.records[0].metric_name == "Invocations"
        assert result.records[0].statistic == "Sum"
        assert result.records[0].value == Decimal("42.0")
        assert result.metrics_without_data == [
            "Errors",
            "Duration",
            "Throttles",
            "ConcurrentExecutions",
        ]

    @pytest.mark.asyncio
    async def test_function_not_found_raises_404(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await service.get_function_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _FUNCTION_NAME,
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
                await service.get_function_metrics(
                    _USER_ID,
                    _ACCOUNT_DB_ID,
                    _FUNCTION_NAME,
                    _START,
                    _END,
                )

        assert exc_info.value.status_code == 502

    @pytest.mark.asyncio
    async def test_invalid_metric_raises_422(self, service):
        with pytest.raises(HTTPException) as exc_info:
            await service.get_function_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _FUNCTION_NAME,
                _START,
                _END,
                metric_names=["BadMetric"],
            )

        assert exc_info.value.status_code == 422
