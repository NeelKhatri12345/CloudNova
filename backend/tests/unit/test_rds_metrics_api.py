"""API-level tests for RDS/Aurora CloudWatch metrics endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.metrics import _get_rds_metrics_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.inventory import ResourceType
from app.schemas.rds_metrics import RDSMetricRecord, RDSMetricsResponse

_INSTANCE_API = "/api/v1/metrics/rds/instance"
_CLUSTER_API = "/api/v1/metrics/rds/cluster"
_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_DB_ID = "prod-db-1"
_CLUSTER_ID = "aurora-prod"
_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _mock_user() -> MagicMock:
    user = MagicMock()
    user.id = 7
    user.is_active = True
    return user


def _rds_response(resource_id: str, resource_type: str) -> RDSMetricsResponse:
    return RDSMetricsResponse(
        account_id=_ACCOUNT_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        resource_id=resource_id,
        resource_type=resource_type,
        region="us-east-1",
        start_time=_START,
        end_time=_END,
        records=[
            RDSMetricRecord(
                account_id=_ACCOUNT_ID,
                resource_id=resource_id,
                resource_type=resource_type,
                region="us-east-1",
                metric_name="CPUUtilization",
                timestamp=_START,
                value=Decimal("12.5"),
                unit="Percent",
                statistic="Average",
            )
        ],
        metrics_requested=["CPUUtilization"],
        metrics_with_data=["CPUUtilization"],
        metrics_without_data=[],
    )


def _lifecycle_patches():
    return (
        patch("app.main.start_scheduler", new=AsyncMock()),
        patch("app.main.stop_scheduler", new=AsyncMock()),
        patch("app.main.start_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.stop_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.dispose_engine", new=AsyncMock()),
    )


@pytest.fixture()
def client():
    user = _mock_user()
    rds_svc = MagicMock()
    rds_svc.get_db_instance_metrics = AsyncMock(
        return_value=_rds_response(_DB_ID, ResourceType.RDS_INSTANCE.value)
    )
    rds_svc.get_cluster_metrics = AsyncMock(
        return_value=_rds_response(_CLUSTER_ID, ResourceType.RDS_CLUSTER.value)
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_rds_metrics_service] = lambda: rds_svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._rds_svc = rds_svc
        yield c

    app.dependency_overrides.clear()


class TestRdsInstanceMetricsApi:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_INSTANCE_API}/{_DB_ID}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_includes_resource_type(self, client):
        body = client.get(f"{_INSTANCE_API}/{_DB_ID}?account_id={_ACCOUNT_ID}").json()
        assert body["resource_type"] == ResourceType.RDS_INSTANCE.value
        assert body["records"][0]["metric_name"] == "CPUUtilization"

    def test_requires_auth(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.get(f"{_INSTANCE_API}/{_DB_ID}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401


class TestRdsClusterMetricsApi:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_CLUSTER_API}/{_CLUSTER_ID}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_includes_cluster_resource_type(self, client):
        body = client.get(f"{_CLUSTER_API}/{_CLUSTER_ID}?account_id={_ACCOUNT_ID}").json()
        assert body["resource_type"] == ResourceType.RDS_CLUSTER.value

    def test_service_502_propagates(self, client):
        client._rds_svc.get_cluster_metrics = AsyncMock(
            side_effect=HTTPException(
                status_code=502, detail="CloudWatch API error: throttled"
            )
        )
        resp = client.get(f"{_CLUSTER_API}/{_CLUSTER_ID}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 502

    def test_invalid_time_range_returns_422(self, client):
        resp = client.get(
            f"{_CLUSTER_API}/{_CLUSTER_ID}?account_id={_ACCOUNT_ID}"
            "&start_time=2026-07-08T00:00:00Z&end_time=2026-07-01T00:00:00Z"
        )
        assert resp.status_code == 422
