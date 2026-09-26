"""API tests for savings measurement endpoints."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.savings import _get_savings_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.models.enums import SavingsMeasurementBasis, SavingsMeasurementStatus
from app.schemas.savings import (
    SavingsMeasurementListResponse,
    SavingsMeasurementResponse,
    SavingsSummaryResponse,
)

_API = "/api/v1/savings"


def _mock_user():
    user = MagicMock()
    user.id = 7
    user.is_active = True
    return user


def _measurement_response():
    return SavingsMeasurementResponse(
        id=1,
        approval_request_id=10,
        aws_account_id=42,
        rule_id="ec2_idle_underutilized",
        resource_id="i-abc",
        resource_type="ec2:instance",
        service="ec2",
        region="us-east-1",
        estimated_savings=Decimal("30.00"),
        currency="USD",
        realized_savings=Decimal("25.00"),
        realized_savings_monthly=Decimal("24.00"),
        measurement_status=SavingsMeasurementStatus.MEASURED,
        measurement_basis=SavingsMeasurementBasis.SERVICE_REGION_ALLOCATED,
        details={},
        created_at="2026-08-01T00:00:00Z",
        updated_at="2026-08-01T00:00:00Z",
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
    svc = MagicMock()
    svc.list_for_account = AsyncMock(
        return_value=SavingsMeasurementListResponse(
            measurements=[_measurement_response()],
            total=1,
        )
    )
    svc.measure_for_approval = AsyncMock(return_value=_measurement_response())
    svc.get_summary = AsyncMock(
        return_value=SavingsSummaryResponse(
            account_id=42,
            aws_account_id="123456789012",
            total_estimated_monthly_savings=Decimal("30.00"),
            total_realized_monthly_savings=Decimal("24.00"),
            measured_count=1,
            awaiting_data_count=0,
            insufficient_data_count=0,
            currency="USD",
        )
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_savings_service] = lambda: svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        yield c

    app.dependency_overrides.clear()


class TestSavingsApi:
    def test_list_measurements(self, client):
        resp = client.get("/api/v1/savings/measurements?account_id=42")
        assert resp.status_code == 200
        assert resp.json()["total"] == 1

    def test_get_measurement_by_approval(self, client):
        resp = client.get("/api/v1/savings/measurements/10")
        assert resp.status_code == 200
        assert resp.json()["realized_savings"] == "25.00"

    def test_summary(self, client):
        resp = client.get("/api/v1/savings/summary?account_id=42")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_estimated_monthly_savings"] == "30.00"
        assert body["total_realized_monthly_savings"] == "24.00"

    def test_requires_auth(self):
        patches = _lifecycle_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
            app, raise_server_exceptions=False
        ) as c:
            resp = c.get("/api/v1/savings/measurements?account_id=42")
        assert resp.status_code == 401
