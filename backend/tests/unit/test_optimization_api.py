"""API-level tests for GET /optimization/findings."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.optimization import _get_optimization_engine
from app.core.auth_deps import get_current_active_user
from app.main import app
from app.schemas.optimization import (
    FindingConfidence,
    FindingSeverity,
    OptimizationFinding,
    OptimizationFindingsResponse,
)

_API = "/api/v1/optimization/findings"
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


def _findings_response() -> OptimizationFindingsResponse:
    return OptimizationFindingsResponse(
        account_id=_ACCOUNT_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        cost_start_date=_COST_START,
        cost_end_date=_COST_END,
        metrics_start_time=_METRICS_START,
        metrics_end_time=_METRICS_END,
        total=1,
        findings=[
            OptimizationFinding(
                account_id=_ACCOUNT_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                resource_id="vol-orphan",
                resource_type="ebs:volume",
                service="ebs",
                region="us-east-1",
                rule_id="ebs_unattached",
                title="Unattached EBS volume",
                severity=FindingSeverity.HIGH,
                reason="EBS volume is not attached to any EC2 instance.",
                evidence={"status": "available"},
                estimated_monthly_savings=Decimal("10.00"),
                currency="USD",
                confidence=FindingConfidence.HIGH,
                recommended_action="Delete the unused volume after snapshot if needed.",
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
    opt_engine = MagicMock()
    opt_engine.get_findings = AsyncMock(return_value=_findings_response())

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[_get_optimization_engine] = lambda: opt_engine

    patches = _lifecycle_patches()
    with patches[0], patches[1], patches[2], patches[3], patches[4], TestClient(
        app, raise_server_exceptions=True
    ) as c:
        c._opt_engine = opt_engine
        yield c

    app.dependency_overrides.clear()


class TestOptimizationApi:
    def test_success_returns_200(self, client):
        resp = client.get(f"{_API}?account_id={_ACCOUNT_ID}")
        assert resp.status_code == 200

    def test_response_shape(self, client):
        body = client.get(f"{_API}?account_id={_ACCOUNT_ID}").json()
        assert body["total"] == 1
        finding = body["findings"][0]
        assert finding["rule_id"] == "ebs_unattached"
        assert finding["estimated_monthly_savings"] == "10.00"
        assert finding["confidence"] == "high"

    def test_passes_filters_to_engine(self, client):
        client.get(
            f"{_API}?account_id={_ACCOUNT_ID}"
            "&resource_type=ebs:volume&service=ebs&region=us-east-1&severity=high"
        )
        kwargs = client._opt_engine.get_findings.call_args.kwargs
        assert kwargs["resource_type"] == "ebs:volume"
        assert kwargs["service"] == "ebs"
        assert kwargs["region"] == "us-east-1"
        assert kwargs["severity"] == FindingSeverity.HIGH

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
