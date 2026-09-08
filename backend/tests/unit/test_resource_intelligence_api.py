"""API-level tests for GET /intelligence/resources."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.intelligence import _get_intelligence_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.cost_correlation import CostAttributionLevel
from app.schemas.resource_intelligence import (
    DataSourceStatus,
    IntelligenceMetricPoint,
    ResourceCostIntelligence,
    ResourceIntelligenceRecord,
    ResourceIntelligenceResponse,
    ResourceMetricsIntelligence,
)

_API = "/api/v1/intelligence/resources"
_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_COST_START = date(2026, 7, 1)
_COST_END = date(2026, 7, 31)
_METRICS_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_METRICS_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _mock_user() -> MagicMock:
    user = MagicMock()
    user.id = 7
    user.is_active = True
    return user


def _intelligence_response() -> ResourceIntelligenceResponse:
    return ResourceIntelligenceResponse(
        account_id=_ACCOUNT_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        cost_start_date=_COST_START,
        cost_end_date=_COST_END,
        metrics_start_time=_METRICS_START,
        metrics_end_time=_METRICS_END,
        total=1,
        resources=[
            ResourceIntelligenceRecord(
                account_id=_ACCOUNT_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                resource_id="i-abc",
                resource_type="ec2:instance",
                service="ec2",
                region="us-east-1",
                status="running",
                metadata={"billable": True},
                cost=Decimal("12.50"),
                currency="USD",
                cost_attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
                cost_detail=ResourceCostIntelligence(
                    status=DataSourceStatus.AVAILABLE,
                    cost=Decimal("12.50"),
                    currency="USD",
                    attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
                ),
                metrics=ResourceMetricsIntelligence(
                    status=DataSourceStatus.AVAILABLE,
                    records=[
                        IntelligenceMetricPoint(
                            metric_name="CPUUtilization",
                            timestamp=_METRICS_START,
                            value=Decimal("30.0"),
                            unit="Percent",
                            statistic="Average",
                        )
                    ],
                    metrics_with_data=["CPUUtilization"],
                ),
            )
        ],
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
    intel_svc = MagicMock()
    intel_svc.get_resources = AsyncMock(return_value=_intelligence_response())

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_intelligence_service] = lambda: intel_svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._intel_svc = intel_svc
        yield c

    app.dependency_overrides.clear()


class TestResourceIntelligenceApi:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_API}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_shape(self, client):
        body = client.get(f"{_API}?account_id={_ACCOUNT_ID}").json()
        assert body["total"] == 1
        record = body["resources"][0]
        assert record["cost"] == "12.50"
        assert record["cost_attribution"] == "service_region_allocated"
        assert record["metrics"]["status"] == "available"
        assert record["metrics"]["records"][0]["metric_name"] == "CPUUtilization"

    def test_passes_filters_to_service(self, client):
        client.get(
            f"{_API}?account_id={_ACCOUNT_ID}"
            "&resource_type=ec2:instance&service=ec2&region=us-east-1"
        )
        kwargs = client._intel_svc.get_resources.call_args.kwargs
        assert kwargs["resource_type"] == "ec2:instance"
        assert kwargs["service"] == "ec2"
        assert kwargs["region"] == "us-east-1"

    def test_requires_auth(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.get(f"{_API}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_missing_account_id_returns_422(self, client):
        resp = client.get(_API)
        assert resp.status_code == 422

    def test_invalid_cost_date_range_returns_422(self, client):
        resp = client.get(
            f"{_API}?account_id={_ACCOUNT_ID}"
            "&start_date=2026-07-31&end_date=2026-07-01"
        )
        assert resp.status_code == 422
