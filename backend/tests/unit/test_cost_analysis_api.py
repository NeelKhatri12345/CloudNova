"""
API-level tests for GET /cost/analysis/* endpoints.

Mocks CostAnalysisService — no real database or AWS calls.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.cost import _get_cost_analysis_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.cost_analytics import RankedEntry
from app.schemas.cost_api import DailyCostAnalysisResponse, ServiceCostAnalysisResponse
from app.schemas.cost_explorer import DailyServiceCostRecord

_API = "/api/v1/cost/analysis"
_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_START = date(2026, 7, 1)
_END = date(2026, 7, 31)


def _mock_user(user_id: int = 7) -> MagicMock:
    user = MagicMock()
    user.id = user_id
    user.is_active = True
    return user


def _daily_response() -> DailyCostAnalysisResponse:
    return DailyCostAnalysisResponse(
        aws_account_id=_AWS_ACCOUNT_ID,
        start_date=_START,
        end_date=_END,
        currency="USD",
        total_cost=Decimal("40.00"),
        records=[
            DailyServiceCostRecord(
                usage_date=_START,
                service="Amazon EC2",
                amount=Decimal("40.00"),
                currency="USD",
            )
        ],
    )


def _service_response() -> ServiceCostAnalysisResponse:
    return ServiceCostAnalysisResponse(
        aws_account_id=_AWS_ACCOUNT_ID,
        start_date=_START,
        end_date=_END,
        currency="USD",
        total_cost=Decimal("1000.00"),
        services=[
            RankedEntry(
                name="Amazon EC2",
                amount=Decimal("800.00"),
                currency="USD",
                percentage=Decimal("80.00"),
            )
        ],
    )


def _make_analysis_svc() -> MagicMock:
    svc = MagicMock()
    svc.get_daily_costs = AsyncMock(return_value=_daily_response())
    svc.get_service_summary = AsyncMock(return_value=_service_response())
    return svc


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
    analysis_svc = _make_analysis_svc()

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_cost_analysis_service] = lambda: analysis_svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._analysis_svc = analysis_svc
        c._user = user
        yield c

    app.dependency_overrides.clear()


@pytest.fixture()
def no_auth_client():
    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=False
    ) as c:
        yield c
    app.dependency_overrides.clear()


class TestAuthRequired:
    def test_daily_requires_auth(self, no_auth_client):
        resp = no_auth_client.get(
            f"{_API}/daily?account_id={_ACCOUNT_ID}"
        )
        assert resp.status_code == 401

    def test_services_requires_auth(self, no_auth_client):
        resp = no_auth_client.get(
            f"{_API}/services?account_id={_ACCOUNT_ID}"
        )
        assert resp.status_code == 401


class TestGetAnalysisDaily:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_API}/daily?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_shape(self, client):
        body = client.get(f"{_API}/daily?account_id={_ACCOUNT_ID}").json()
        assert body["aws_account_id"] == _AWS_ACCOUNT_ID
        assert body["start_date"] == _START.isoformat()
        assert body["end_date"] == _END.isoformat()
        assert body["currency"] == "USD"
        assert body["total_cost"] == "40.00"
        assert len(body["records"]) == 1
        assert body["records"][0]["date"] == _START.isoformat()
        assert body["records"][0]["service"] == "Amazon EC2"

    def test_passes_user_and_dates_to_service(self, client):
        client.get(
            f"{_API}/daily?account_id={_ACCOUNT_ID}"
            f"&start_date={_START.isoformat()}&end_date={_END.isoformat()}"
        )
        call_kwargs = client._analysis_svc.get_daily_costs.call_args.kwargs
        assert call_kwargs["user_id"] == client._user.id
        assert call_kwargs["account_id"] == _ACCOUNT_ID
        assert call_kwargs["start_date"] == _START
        assert call_kwargs["end_date"] == _END

    def test_missing_account_id_returns_422(self, client):
        resp = client.get(f"{_API}/daily")
        assert resp.status_code == 422

    def test_invalid_date_range_returns_422(self, client):
        resp = client.get(
            f"{_API}/daily?account_id={_ACCOUNT_ID}"
            f"&start_date=2026-07-31&end_date=2026-07-01"
        )
        assert resp.status_code == 422

    def test_equal_dates_returns_422(self, client):
        resp = client.get(
            f"{_API}/daily?account_id={_ACCOUNT_ID}"
            f"&start_date=2026-07-01&end_date=2026-07-01"
        )
        assert resp.status_code == 422

    def test_service_404_propagates(self, client):
        client._analysis_svc.get_daily_costs = AsyncMock(
            side_effect=HTTPException(
                status_code=404, detail="AWS account not found or inactive."
            )
        )
        resp = client.get(f"{_API}/daily?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 404

    def test_service_502_propagates(self, client):
        client._analysis_svc.get_daily_costs = AsyncMock(
            side_effect=HTTPException(
                status_code=502, detail="Cost Explorer API error: Access denied"
            )
        )
        resp = client.get(f"{_API}/daily?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 502

    def test_default_date_range_last_30_days(self, client):
        today = datetime.now(timezone.utc).date()
        expected_start = today - timedelta(days=30)

        client.get(f"{_API}/daily?account_id={_ACCOUNT_ID}")

        call_kwargs = client._analysis_svc.get_daily_costs.call_args.kwargs
        assert call_kwargs["start_date"] == expected_start
        assert call_kwargs["end_date"] == today


class TestGetAnalysisServices:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_API}/services?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_shape(self, client):
        body = client.get(f"{_API}/services?account_id={_ACCOUNT_ID}").json()
        assert body["aws_account_id"] == _AWS_ACCOUNT_ID
        assert body["currency"] == "USD"
        assert body["total_cost"] == "1000.00"
        assert len(body["services"]) == 1
        assert body["services"][0]["name"] == "Amazon EC2"
        assert body["services"][0]["percentage"] == "80.00"

    def test_passes_user_and_dates_to_service(self, client):
        client.get(
            f"{_API}/services?account_id={_ACCOUNT_ID}"
            f"&start_date={_START.isoformat()}&end_date={_END.isoformat()}"
        )
        call_kwargs = client._analysis_svc.get_service_summary.call_args.kwargs
        assert call_kwargs["user_id"] == client._user.id
        assert call_kwargs["account_id"] == _ACCOUNT_ID
        assert call_kwargs["start_date"] == _START
        assert call_kwargs["end_date"] == _END

    def test_invalid_date_range_returns_422(self, client):
        resp = client.get(
            f"{_API}/services?account_id={_ACCOUNT_ID}"
            f"&start_date=2026-07-31&end_date=2026-07-01"
        )
        assert resp.status_code == 422

    def test_service_502_propagates(self, client):
        client._analysis_svc.get_service_summary = AsyncMock(
            side_effect=HTTPException(
                status_code=502, detail="Cost Explorer API error: throttled"
            )
        )
        resp = client.get(f"{_API}/services?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 502
