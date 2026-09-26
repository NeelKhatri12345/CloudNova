"""API-level tests for GET /cost/correlation."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.cost import _get_cost_correlation_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.cost_correlation import (
    CostAttributionLevel,
    CostCorrelationResponse,
    CostCorrelationSummary,
    CorrelatedResourceCost,
)

_API = "/api/v1/cost/correlation"
_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_START = date(2026, 7, 1)
_END = date(2026, 7, 31)


def _mock_user(user_id: int = 7) -> MagicMock:
    user = MagicMock()
    user.id = user_id
    user.is_active = True
    return user


def _correlation_response() -> CostCorrelationResponse:
    return CostCorrelationResponse(
        account_id=_ACCOUNT_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        start_date=_START,
        end_date=_END,
        currency="USD",
        resources=[
            CorrelatedResourceCost(
                account_id=_ACCOUNT_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                resource_id="i-abc",
                resource_type="ec2:instance",
                service="ec2",
                region="us-east-1",
                status="running",
                cost=Decimal("25.0000"),
                currency="USD",
                attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
                pool_service="ec2",
                pool_region="us-east-1",
                pool_total=Decimal("50.00"),
                resources_in_pool=2,
            )
        ],
        unmatched_costs=[],
        unmatched_resources=[],
        summary=CostCorrelationSummary(
            total_cost=Decimal("50.00"),
            allocated_cost=Decimal("25.0000"),
            unattributed_cost=Decimal("25.0000"),
            resource_count=1,
            resources_with_cost=1,
            resources_without_cost=0,
            unmatched_cost_entries=0,
            unmatched_resource_entries=0,
        ),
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
    correlation_svc = MagicMock()
    correlation_svc.get_correlation = AsyncMock(return_value=_correlation_response())

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_cost_correlation_service] = lambda: correlation_svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._correlation_svc = correlation_svc
        c._user = user
        yield c

    app.dependency_overrides.clear()


class TestGetCostCorrelation:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_API}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_includes_allocated_resource(self, client):
        body = client.get(f"{_API}?account_id={_ACCOUNT_ID}").json()
        assert body["aws_account_id"] == _AWS_ACCOUNT_ID
        assert body["resources"][0]["cost"] == "25.0000"
        assert body["resources"][0]["attribution"] == "service_region_allocated"

    def test_requires_auth(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.get(f"{_API}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_invalid_date_range_returns_422(self, client):
        resp = client.get(
            f"{_API}?account_id={_ACCOUNT_ID}&start_date=2026-07-31&end_date=2026-07-01"
        )
        assert resp.status_code == 422

    def test_service_404_propagates(self, client):
        client._correlation_svc.get_correlation = AsyncMock(
            side_effect=HTTPException(status_code=404, detail="AWS account not found or inactive.")
        )
        resp = client.get(f"{_API}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 404
