"""
API-level tests for the five /cost endpoints.

Strategy
--------
* Dependency overrides replace all I/O boundaries (auth, DB, services)
  so the tests run without a real database, Redis, or AWS.
* ``fastapi.testclient.TestClient`` is used synchronously; it wraps the
  async route handlers in its own event loop.
* A shared ``client`` fixture installs the overrides and tears them down
  after each test class.
* Each test exercises exactly one concern (status code, validation error,
  body shape, default params, service-error propagation, etc.).

Run with::

    pytest tests/unit/test_cost_api.py -v
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.api.cost import _get_analytics_service, _get_cost_sync_service
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.cost_analytics import (
    CostAnalyticsResponse,
    MonthlySpendPoint,
    RankedEntry,
    SpendDataPoint,
    TrendDataPoint,
)
from app.schemas.cost_sync import CostSyncResponse
from app.schemas.cost_explorer import CostMetric, Granularity

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_API = "/api/v1/cost"
_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_START = date(2026, 7, 1)
_END = date(2026, 7, 31)


# ---------------------------------------------------------------------------
# Mock data builders
# ---------------------------------------------------------------------------


def _mock_user(user_id: int = 7) -> MagicMock:
    user = MagicMock()
    user.id = user_id
    user.is_active = True
    return user


def _analytics_response(
    *,
    aws_account_id: str = _AWS_ACCOUNT_ID,
    start_date: date = _START,
    end_date: date = _END,
    total_spend: Decimal = Decimal("1234.56"),
) -> CostAnalyticsResponse:
    return CostAnalyticsResponse(
        aws_account_id=aws_account_id,
        start_date=start_date,
        end_date=end_date,
        currency="USD",
        total_spend=total_spend,
        daily_spend=[SpendDataPoint(date=_START, amount=Decimal("40.00"), currency="USD")],
        monthly_spend=[MonthlySpendPoint(year=2026, month=7, amount=total_spend, currency="USD")],
        top_services=[
            RankedEntry(name="Amazon EC2", amount=Decimal("800"), percentage=Decimal("64.84"))
        ],
        top_regions=[
            RankedEntry(name="us-east-1", amount=Decimal("1000"), percentage=Decimal("81.03"))
        ],
        spend_trend=[TrendDataPoint(date=_START, amount=Decimal("40.00"), currency="USD")],
        month_over_month=None,
    )


def _sync_response() -> CostSyncResponse:
    return CostSyncResponse(
        aws_account_id=_AWS_ACCOUNT_ID,
        synced_at=datetime(2026, 7, 31, 12, 0, 0, tzinfo=timezone.utc),
        granularity=Granularity.DAILY,
        metric=CostMetric.UNBLENDED_COST,
        imported=100,
        updated=5,
        skipped=20,
        total_fetched=125,
        errors=[],
    )


def _make_analytics_svc(response: Optional[CostAnalyticsResponse] = None) -> MagicMock:
    svc = MagicMock()
    svc.get_analytics = AsyncMock(return_value=response or _analytics_response())
    return svc


def _make_sync_svc(response: Optional[CostSyncResponse] = None) -> MagicMock:
    svc = MagicMock()
    svc.sync = AsyncMock(return_value=response or _sync_response())
    return svc


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _lifecycle_patches():
    """Context manager that prevents the APScheduler / DB engine from running.

    ``TestClient`` used as a context manager fires ``@app.on_event("startup")``
    which starts the real APScheduler.  After the first test tears down, the
    event loop is closed and subsequent tests cannot restart the scheduler.

    Patching ``start_scheduler``, ``stop_scheduler``, and ``dispose_engine``
    at the ``app.main`` module level (where they were imported) replaces them
    with no-op AsyncMocks for the lifetime of each test.
    """
    return (
        patch("app.main.start_scheduler", new=AsyncMock()),
        patch("app.main.stop_scheduler", new=AsyncMock()),
        patch("app.main.start_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.stop_cost_sync_scheduler", new=AsyncMock()),
        patch("app.main.dispose_engine", new=AsyncMock()),
    )


@pytest.fixture()
def client():
    """TestClient with auth + service dependencies overridden."""
    user = _mock_user()
    analytics_svc = _make_analytics_svc()
    sync_svc = _make_sync_svc()

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_analytics_service] = lambda: analytics_svc
    app.dependency_overrides[_get_cost_sync_service] = lambda: sync_svc

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._analytics_svc = analytics_svc
        c._sync_svc = sync_svc
        c._user = user
        yield c

    app.dependency_overrides.clear()


@pytest.fixture()
def no_auth_client():
    """TestClient with NO auth override — for testing 401 responses."""
    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=False
    ) as c:
        yield c
    app.dependency_overrides.clear()


# ===========================================================================
# Authentication guard
# ===========================================================================


class TestAuthRequired:
    """Every endpoint must reject unauthenticated requests with HTTP 401."""

    def test_summary_requires_auth(self, no_auth_client):
        resp = no_auth_client.get(f"{_API}/summary?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_trend_requires_auth(self, no_auth_client):
        resp = no_auth_client.get(f"{_API}/trend?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_services_requires_auth(self, no_auth_client):
        resp = no_auth_client.get(f"{_API}/services?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_regions_requires_auth(self, no_auth_client):
        resp = no_auth_client.get(f"{_API}/regions?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 401

    def test_sync_requires_auth(self, no_auth_client):
        resp = no_auth_client.post(f"{_API}/sync", json={"account_id": 1})
        assert resp.status_code == 401


# ===========================================================================
# POST /costs/sync
# ===========================================================================


class TestPostSync:
    def test_sync_success_returns_200(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": 1, "days": 30})
        assert resp.status_code == 200

    def test_sync_response_shape(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": 1})
        body = resp.json()
        assert "aws_account_id" in body
        assert "synced_at" in body
        assert "imported" in body
        assert "updated" in body
        assert "skipped" in body
        assert "total_fetched" in body
        assert "errors" in body

    def test_sync_response_values(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": 1})
        body = resp.json()
        assert body["aws_account_id"] == _AWS_ACCOUNT_ID
        assert body["imported"] == 100
        assert body["updated"] == 5
        assert body["skipped"] == 20
        assert body["total_fetched"] == 125
        assert body["errors"] == []

    def test_sync_missing_account_id_returns_422(self, client):
        resp = client.post(f"{_API}/sync", json={})
        assert resp.status_code == 422

    def test_sync_account_id_zero_returns_422(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": 0})
        assert resp.status_code == 422

    def test_sync_account_id_negative_returns_422(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": -1})
        assert resp.status_code == 422

    def test_sync_days_out_of_range_returns_422(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": 1, "days": 400})
        assert resp.status_code == 422

    def test_sync_days_zero_returns_422(self, client):
        resp = client.post(f"{_API}/sync", json={"account_id": 1, "days": 0})
        assert resp.status_code == 422

    def test_sync_default_days_is_30(self, client):
        """Omitting ``days`` should use the default (30) without error."""
        resp = client.post(f"{_API}/sync", json={"account_id": 1})
        assert resp.status_code == 200

    def test_sync_passes_user_id_to_service(self, client):
        client.post(f"{_API}/sync", json={"account_id": 1})
        call_kwargs = client._sync_svc.sync.call_args
        assert call_kwargs.kwargs["user_id"] == client._user.id

    def test_sync_passes_request_to_service(self, client):
        client.post(f"{_API}/sync", json={"account_id": 5, "days": 7})
        call_kwargs = client._sync_svc.sync.call_args
        assert call_kwargs.kwargs["request"].account_id == 5
        assert call_kwargs.kwargs["request"].days == 7

    def test_sync_service_404_propagates(self, client):
        from fastapi import HTTPException

        client._sync_svc.sync = AsyncMock(
            side_effect=HTTPException(status_code=404, detail="Account not found.")
        )
        resp = client.post(f"{_API}/sync", json={"account_id": 999})
        assert resp.status_code == 404

    def test_sync_service_502_propagates(self, client):
        from fastapi import HTTPException

        client._sync_svc.sync = AsyncMock(
            side_effect=HTTPException(status_code=502, detail="CE error.")
        )
        resp = client.post(f"{_API}/sync", json={"account_id": 1})
        assert resp.status_code == 502


# ===========================================================================
# GET /costs/summary
# ===========================================================================


class TestGetSummary:
    def test_summary_success_returns_200(self, client):
        resp = client.get(
            f"{_API}/summary",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
            },
        )
        assert resp.status_code == 200

    def test_summary_response_shape(self, client):
        resp = client.get(f"{_API}/summary", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "aws_account_id" in body
        assert "start_date" in body
        assert "end_date" in body
        assert "total_spend" in body
        assert "daily_spend" in body
        assert "monthly_spend" in body

    def test_summary_response_values(self, client):
        resp = client.get(f"{_API}/summary", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert body["aws_account_id"] == _AWS_ACCOUNT_ID
        assert body["total_spend"] == "1234.56"
        assert len(body["daily_spend"]) == 1
        assert len(body["monthly_spend"]) == 1

    def test_summary_missing_account_id_returns_422(self, client):
        resp = client.get(f"{_API}/summary")
        assert resp.status_code == 422

    def test_summary_account_id_zero_returns_422(self, client):
        resp = client.get(f"{_API}/summary", params={"account_id": 0})
        assert resp.status_code == 422

    def test_summary_start_equals_end_returns_422(self, client):
        resp = client.get(
            f"{_API}/summary",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-01",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422

    def test_summary_start_after_end_returns_422(self, client):
        resp = client.get(
            f"{_API}/summary",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-31",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422

    def test_summary_invalid_date_format_returns_422(self, client):
        resp = client.get(
            f"{_API}/summary",
            params={"account_id": _ACCOUNT_ID, "start_date": "not-a-date"},
        )
        assert resp.status_code == 422

    def test_summary_uses_default_dates_when_omitted(self, client):
        """Omitting dates must not raise — defaults are applied."""
        resp = client.get(f"{_API}/summary", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200

    def test_summary_passes_correct_dates_to_service(self, client):
        client.get(
            f"{_API}/summary",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
            },
        )
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.start_date == date(2026, 7, 1)
        assert request_arg.end_date == date(2026, 7, 31)

    def test_summary_passes_account_id_to_service(self, client):
        client.get(f"{_API}/summary", params={"account_id": 99})
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.account_id == 99

    def test_summary_service_404_propagates(self, client):
        from fastapi import HTTPException

        client._analytics_svc.get_analytics = AsyncMock(
            side_effect=HTTPException(status_code=404, detail="Account not found.")
        )
        resp = client.get(f"{_API}/summary", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 404


# ===========================================================================
# GET /costs/trend
# ===========================================================================


class TestGetTrend:
    def test_trend_success_returns_200(self, client):
        resp = client.get(f"{_API}/trend", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200

    def test_trend_response_shape(self, client):
        resp = client.get(f"{_API}/trend", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "aws_account_id" in body
        assert "spend_trend" in body
        assert "month_over_month" in body

    def test_trend_response_does_not_include_spend_totals(self, client):
        """Trend endpoint is focused — does NOT return total_spend, daily_spend, etc."""
        resp = client.get(f"{_API}/trend", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "total_spend" not in body
        assert "top_services" not in body

    def test_trend_missing_account_id_returns_422(self, client):
        resp = client.get(f"{_API}/trend")
        assert resp.status_code == 422

    def test_trend_start_after_end_returns_422(self, client):
        resp = client.get(
            f"{_API}/trend",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-08-01",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422

    def test_trend_mom_null_when_service_returns_none(self, client):
        resp = client.get(f"{_API}/trend", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert body["month_over_month"] is None

    def test_trend_passes_correct_params_to_service(self, client):
        client.get(
            f"{_API}/trend",
            params={"account_id": 7, "start_date": "2026-06-01", "end_date": "2026-06-30"},
        )
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.account_id == 7
        assert request_arg.start_date == date(2026, 6, 1)
        assert request_arg.end_date == date(2026, 6, 30)


# ===========================================================================
# GET /costs/services
# ===========================================================================


class TestGetServices:
    def test_services_success_returns_200(self, client):
        resp = client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200

    def test_services_response_shape(self, client):
        resp = client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "aws_account_id" in body
        assert "total_spend" in body
        assert "top_services" in body

    def test_services_response_does_not_include_trend(self, client):
        resp = client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "spend_trend" not in body
        assert "daily_spend" not in body

    def test_services_top_services_content(self, client):
        resp = client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID})
        services = resp.json()["top_services"]
        assert len(services) == 1
        assert services[0]["name"] == "Amazon EC2"

    def test_services_missing_account_id_returns_422(self, client):
        resp = client.get(f"{_API}/services")
        assert resp.status_code == 422

    def test_services_start_after_end_returns_422(self, client):
        resp = client.get(
            f"{_API}/services",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-08-01",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422

    def test_services_top_n_above_max_returns_422(self, client):
        resp = client.get(
            f"{_API}/services",
            params={"account_id": _ACCOUNT_ID, "top_n": 51},
        )
        assert resp.status_code == 422

    def test_services_top_n_zero_returns_422(self, client):
        resp = client.get(
            f"{_API}/services",
            params={"account_id": _ACCOUNT_ID, "top_n": 0},
        )
        assert resp.status_code == 422

    def test_services_default_top_n_is_10(self, client):
        """Omitting top_n must use default (10) without error."""
        resp = client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.top_n == 10

    def test_services_custom_top_n_forwarded_to_service(self, client):
        client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID, "top_n": 25})
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.top_n == 25

    def test_services_service_404_propagates(self, client):
        from fastapi import HTTPException

        client._analytics_svc.get_analytics = AsyncMock(
            side_effect=HTTPException(status_code=404, detail="Account not found.")
        )
        resp = client.get(f"{_API}/services", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 404


# ===========================================================================
# GET /costs/regions
# ===========================================================================


class TestGetRegions:
    def test_regions_success_returns_200(self, client):
        resp = client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200

    def test_regions_response_shape(self, client):
        resp = client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "aws_account_id" in body
        assert "total_spend" in body
        assert "top_regions" in body

    def test_regions_response_does_not_include_services(self, client):
        resp = client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID})
        body = resp.json()
        assert "top_services" not in body

    def test_regions_top_regions_content(self, client):
        resp = client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID})
        regions = resp.json()["top_regions"]
        assert len(regions) == 1
        assert regions[0]["name"] == "us-east-1"

    def test_regions_missing_account_id_returns_422(self, client):
        resp = client.get(f"{_API}/regions")
        assert resp.status_code == 422

    def test_regions_start_after_end_returns_422(self, client):
        resp = client.get(
            f"{_API}/regions",
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-09-01",
                "end_date": "2026-08-01",
            },
        )
        assert resp.status_code == 422

    def test_regions_top_n_above_max_returns_422(self, client):
        resp = client.get(
            f"{_API}/regions",
            params={"account_id": _ACCOUNT_ID, "top_n": 51},
        )
        assert resp.status_code == 422

    def test_regions_top_n_zero_returns_422(self, client):
        resp = client.get(
            f"{_API}/regions",
            params={"account_id": _ACCOUNT_ID, "top_n": 0},
        )
        assert resp.status_code == 422

    def test_regions_default_top_n_is_10(self, client):
        resp = client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.top_n == 10

    def test_regions_custom_top_n_forwarded_to_service(self, client):
        client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID, "top_n": 5})
        request_arg = client._analytics_svc.get_analytics.call_args.kwargs["request"]
        assert request_arg.top_n == 5

    def test_regions_service_404_propagates(self, client):
        from fastapi import HTTPException

        client._analytics_svc.get_analytics = AsyncMock(
            side_effect=HTTPException(status_code=404, detail="Account not found.")
        )
        resp = client.get(f"{_API}/regions", params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 404


# ===========================================================================
# Date-range dependency — shared validation logic
# ===========================================================================


class TestDateRangeValidation:
    """Cross-endpoint tests proving the _date_range dependency works uniformly."""

    ENDPOINTS = [
        f"{_API}/summary",
        f"{_API}/trend",
        f"{_API}/services",
        f"{_API}/regions",
    ]

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_start_equals_end_is_rejected_on_all_endpoints(self, client, endpoint):
        resp = client.get(
            endpoint,
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-01",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_start_after_end_is_rejected_on_all_endpoints(self, client, endpoint):
        resp = client.get(
            endpoint,
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-31",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_valid_date_range_succeeds_on_all_endpoints(self, client, endpoint):
        resp = client.get(
            endpoint,
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-01",
                "end_date": "2026-07-31",
            },
        )
        assert resp.status_code == 200

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_omitting_both_dates_uses_defaults(self, client, endpoint):
        resp = client.get(endpoint, params={"account_id": _ACCOUNT_ID})
        assert resp.status_code == 200

    @pytest.mark.parametrize("endpoint", ENDPOINTS)
    def test_422_error_body_mentions_start_and_end(self, client, endpoint):
        resp = client.get(
            endpoint,
            params={
                "account_id": _ACCOUNT_ID,
                "start_date": "2026-07-31",
                "end_date": "2026-07-01",
            },
        )
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert "start_date" in detail
        assert "end_date" in detail


# ===========================================================================
# Route prefixes and tags  (inspected via Python router object, not HTTP)
# ===========================================================================
#
# The OpenAPI docs URL may be disabled in the testing environment
# (``settings.OPENAPI_URL = None``).  We therefore inspect the router object
# directly — the same information, no HTTP round-trip required.
# ===========================================================================


class TestRouterMetadata:
    """Verify the router is mounted at /cost (singular) and has all 5 routes."""

    def test_router_prefix_is_cost(self):
        from app.api.cost import router as cost_router

        assert cost_router.prefix == "/cost", f"Expected prefix '/cost', got '{cost_router.prefix}'"

    def test_all_five_routes_are_registered(self):
        from app.api.cost import router as cost_router

        # FastAPI stores route paths including the router prefix.
        route_paths = {r.path for r in cost_router.routes}
        expected = {"/cost/sync", "/cost/summary", "/cost/trend", "/cost/services", "/cost/regions"}
        missing = expected - route_paths
        assert not missing, f"Router is missing routes: {missing}. Registered: {route_paths}"

    def test_router_tag_is_costs(self):
        from app.api.cost import router as cost_router

        assert "Costs" in cost_router.tags, f"Expected tag 'Costs' in {cost_router.tags}"

    def test_sync_is_post(self):
        from app.api.cost import router as cost_router

        sync_routes = [r for r in cost_router.routes if r.path == "/cost/sync"]
        assert sync_routes, "No /cost/sync route found"
        assert "POST" in sync_routes[0].methods

    def test_get_routes_use_get_method(self):
        from app.api.cost import router as cost_router

        get_paths = {"/cost/summary", "/cost/trend", "/cost/services", "/cost/regions"}
        for route in cost_router.routes:
            if route.path in get_paths:
                assert (
                    "GET" in route.methods
                ), f"Expected GET method on {route.path}, got {route.methods}"
