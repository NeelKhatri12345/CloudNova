"""Unit tests for RDSMetricsService."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.aws.exceptions import AWSPermissionError
from app.schemas.inventory import ResourceType
from app.services.rds_metrics_service import RDSMetricsService

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7
_DB_INSTANCE = "prod-db-1"
_CLUSTER_ID = "aurora-prod"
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


def _mock_resource(resource_id: str, resource_type: str):
    resource = MagicMock()
    resource.resource_id = resource_id
    resource.resource_type = resource_type
    resource.region = _REGION
    return resource


def _raw_rds_metrics():
    ts = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
    return [
        {
            "metric_name": "CPUUtilization",
            "statistic": "Average",
            "unit": "Percent",
            "datapoints": [{"Timestamp": ts, "Average": 15.0, "Unit": "Percent"}],
        },
        {
            "metric_name": "DatabaseConnections",
            "statistic": "Average",
            "unit": "Count",
            "datapoints": [],
        },
        {
            "metric_name": "FreeableMemory",
            "statistic": "Average",
            "unit": "Bytes",
            "datapoints": [],
        },
        {
            "metric_name": "ReadIOPS",
            "statistic": "Average",
            "unit": "Count/Second",
            "datapoints": [],
        },
        {
            "metric_name": "WriteIOPS",
            "statistic": "Average",
            "unit": "Count/Second",
            "datapoints": [],
        },
    ]


@pytest.fixture()
def service():
    svc = RDSMetricsService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    svc.inventory_repo = MagicMock()
    return svc


class TestRdsDbInstanceMetrics:
    @pytest.mark.asyncio
    async def test_normalizes_instance_metrics(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(
            return_value=_mock_resource(_DB_INSTANCE, ResourceType.RDS_INSTANCE.value)
        )
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(return_value=_raw_rds_metrics()),
        ):
            result = await service.get_db_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _DB_INSTANCE,
                _START,
                _END,
            )

        assert result.resource_type == ResourceType.RDS_INSTANCE.value
        assert result.resource_id == _DB_INSTANCE
        assert len(result.records) == 1
        assert result.records[0].metric_name == "CPUUtilization"
        assert result.metrics_without_data == [
            "DatabaseConnections",
            "FreeableMemory",
            "ReadIOPS",
            "WriteIOPS",
        ]

    @pytest.mark.asyncio
    async def test_instance_not_found_raises_404(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await service.get_db_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _DB_INSTANCE,
                _START,
                _END,
            )

        assert exc_info.value.status_code == 404


class TestRdsClusterMetrics:
    @pytest.mark.asyncio
    async def test_normalizes_cluster_metrics(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(
            return_value=_mock_resource(_CLUSTER_ID, ResourceType.RDS_CLUSTER.value)
        )
        with patch(
            "app.services.cloudwatch_metrics_support.run_blocking",
            new=AsyncMock(return_value=_raw_rds_metrics()),
        ):
            result = await service.get_cluster_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _CLUSTER_ID,
                _START,
                _END,
            )

        assert result.resource_type == ResourceType.RDS_CLUSTER.value
        assert result.resource_id == _CLUSTER_ID

    @pytest.mark.asyncio
    async def test_cloudwatch_error_raises_502(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(
            return_value=_mock_resource(_CLUSTER_ID, ResourceType.RDS_CLUSTER.value)
        )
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
                await service.get_cluster_metrics(
                    _USER_ID,
                    _ACCOUNT_DB_ID,
                    _CLUSTER_ID,
                    _START,
                    _END,
                )

        assert exc_info.value.status_code == 502

    @pytest.mark.asyncio
    async def test_invalid_metric_raises_422(self, service):
        service.inventory_repo.get_by_resource_id = AsyncMock(
            return_value=_mock_resource(_DB_INSTANCE, ResourceType.RDS_INSTANCE.value)
        )

        with pytest.raises(HTTPException) as exc_info:
            await service.get_db_instance_metrics(
                _USER_ID,
                _ACCOUNT_DB_ID,
                _DB_INSTANCE,
                _START,
                _END,
                metric_names=["NotARealMetric"],
            )

        assert exc_info.value.status_code == 422
