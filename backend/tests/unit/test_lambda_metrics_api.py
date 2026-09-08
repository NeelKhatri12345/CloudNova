"""API-level tests for GET /metrics/lambda/{resource_id}."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.metrics import _get_lambda_metrics_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.inventory import ResourceType
from app.schemas.lambda_metrics import LambdaMetricRecord, LambdaMetricsResponse

_API = "/api/v1/metrics/lambda"
_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_FUNCTION_NAME = "my-function"
_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _mock_user() -> MagicMock:
    user = MagicMock()
    user.id = 7
    user.is_active = True
    return user


def _lambda_response() -> LambdaMetricsResponse:
    return LambdaMetricsResponse(
        account_id=_ACCOUNT_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        resource_id=_FUNCTION_NAME,
        resource_type=ResourceType.LAMBDA_FUNCTION.value,
        region="us-east-1",
        start_time=_START,
        end_time=_END,
        records=[
            LambdaMetricRecord(
                account_id=_ACCOUNT_ID,
                resource_id=_FUNCTION_NAME,
                resource_type=ResourceType.LAMBDA_FUNCTION.value,
                region="us-east-1",
                metric_name="Invocations",
                timestamp=_START,
                value=Decimal("100"),
                unit="Count",
                statistic="Sum",
            )
        ],
        metrics_requested=["Invocations"],
        metrics_with_data=["Invocations"],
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
    lambda_svc = MagicMock()
    lambda_svc.get_function_metrics = AsyncMock(return_value=_lambda_response())

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_lambda_metrics_service] = lambda: lambda_svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._lambda_svc = lambda_svc
        yield c

    app.dependency_overrides.clear()


class TestLambdaMetricsApi:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_API}/{_FUNCTION_NAME}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_shape(self, client):
        body = client.get(f"{_API}/{_FUNCTION_NAME}?account_id={_ACCOUNT_ID}").json()
        assert body["resource_type"] == ResourceType.LAMBDA_FUNCTION.value
        assert body["records"][0]["metric_name"] == "Invocations"
        assert body["records"][0]["statistic"] == "Sum"

    def test_requires_auth(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.get(f"{_API}/{_FUNCTION_NAME}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_invalid_time_range_returns_422(self, client):
        resp = client.get(
            f"{_API}/{_FUNCTION_NAME}?account_id={_ACCOUNT_ID}"
            "&start_time=2026-07-08T00:00:00Z&end_time=2026-07-01T00:00:00Z"
        )
        assert resp.status_code == 422

    def test_service_502_propagates(self, client):
        client._lambda_svc.get_function_metrics = AsyncMock(
            side_effect=HTTPException(
                status_code=502, detail="CloudWatch API error: throttled"
            )
        )
        resp = client.get(f"{_API}/{_FUNCTION_NAME}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 502
