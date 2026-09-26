"""
Unit tests for SavingsMeasurementService.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.enums import ApprovalStatus, SavingsMeasurementStatus
from app.schemas.cost_correlation import CostAttributionLevel, CorrelatedResourceCost
from app.services.savings_measurement_service import SavingsMeasurementService

_ACCOUNT_ID = 5
_USER_ID = 7
_RESOURCE_ID = "i-abc123"
_NOW = datetime(2026, 8, 1, 12, 0, 0, tzinfo=timezone.utc)


def _make_approval(**kwargs):
    defaults = dict(
        id=1,
        aws_account_id=_ACCOUNT_ID,
        rule_id="ec2_idle_underutilized",
        resource_id=_RESOURCE_ID,
        resource_type="ec2:instance",
        region="us-east-1",
        estimated_savings=Decimal("30.00"),
        currency="USD",
        status=ApprovalStatus.EXECUTED,
        execution_result={
            "success": True,
            "dry_run": False,
            "executed_at": "2026-07-15T12:00:00",
            "details": {
                "verification": {
                    "verified": True,
                    "status": "verified",
                }
            },
        },
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def _correlated(cost: str = "70.00"):
    return CorrelatedResourceCost(
        account_id=_ACCOUNT_ID,
        aws_account_id="123456789012",
        resource_id=_RESOURCE_ID,
        resource_type="ec2:instance",
        service="ec2",
        region="us-east-1",
        status="running",
        cost=Decimal(cost),
        currency="USD",
        attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
        pool_service="ec2",
        pool_region="us-east-1",
        pool_total=Decimal("140.00"),
        resources_in_pool=2,
    )


@pytest.fixture()
def service():
    svc = SavingsMeasurementService(MagicMock())
    svc.settings.SAVINGS_BASELINE_DAYS = 7
    svc.settings.SAVINGS_OBSERVATION_DAYS = 14
    svc.settings.SAVINGS_MIN_OBSERVATION_DAYS = 5
    svc.settings.SAVINGS_CE_DELAY_DAYS = 2
    svc.accounts_repo = MagicMock()
    svc.approval_repo = MagicMock()
    svc.measurement_repo = MagicMock()
    svc.cost_repo = MagicMock()
    svc.correlation_service = MagicMock()
    return svc


class TestEligibility:
    @pytest.mark.asyncio
    async def test_s3_not_applicable(self, service):
        approval = _make_approval(rule_id="s3_lifecycle_opportunity", resource_type="s3:bucket")
        service.measurement_repo.upsert = AsyncMock(side_effect=lambda d: MagicMock(**d, id=1))
        row = await service._compute_and_upsert(_USER_ID, approval)
        assert row.measurement_status == SavingsMeasurementStatus.NOT_APPLICABLE

    @pytest.mark.asyncio
    async def test_dry_run_not_applicable(self, service):
        approval = _make_approval(
            execution_result={
                "success": True,
                "dry_run": True,
                "executed_at": "2026-07-15T12:00:00",
            }
        )
        service.measurement_repo.upsert = AsyncMock(side_effect=lambda d: MagicMock(**d, id=1))
        row = await service._compute_and_upsert(_USER_ID, approval)
        assert row.measurement_status == SavingsMeasurementStatus.NOT_APPLICABLE

    @pytest.mark.asyncio
    async def test_failed_verification(self, service):
        approval = _make_approval(
            execution_result={
                "success": True,
                "dry_run": False,
                "executed_at": "2026-07-15T12:00:00",
                "details": {
                    "verification": {"verified": False, "status": "timeout"},
                },
            }
        )
        service.measurement_repo.upsert = AsyncMock(side_effect=lambda d: MagicMock(**d, id=1))
        row = await service._compute_and_upsert(_USER_ID, approval)
        assert row.measurement_status == SavingsMeasurementStatus.FAILED


def _cost_rows(count: int = 10):
    rows = []
    for i in range(count):
        row = MagicMock()
        row.service_name = "Amazon Elastic Compute Cloud - Compute"
        row.region = "us-east-1"
        row.amount = Decimal("10.00")
        row.usage_date = date(2026, 7, 20 + i)
        row.currency = "USD"
        rows.append(row)
    return rows


class TestSavingsCalculation:
    @pytest.mark.asyncio
    async def test_positive_realized_savings(self, service):
        approval = _make_approval()
        service.cost_repo.list_all_by_date_range = AsyncMock(return_value=_cost_rows(10))
        service.correlation_service.get_correlation = AsyncMock(
            side_effect=[
                MagicMock(resources=[_correlated("100.00")]),
                MagicMock(resources=[_correlated("40.00")]),
            ]
        )
        service.measurement_repo.upsert = AsyncMock(side_effect=lambda d: MagicMock(**d, id=1))

        with patch(
            "app.services.savings_measurement_service.datetime",
        ) as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, tzinfo=timezone.utc)
            mock_dt.fromisoformat = datetime.fromisoformat
            payload = await service._build_measurement_payload(
                _USER_ID,
                approval,
                "ec2",
            )

        assert payload["measurement_status"] == SavingsMeasurementStatus.MEASURED
        assert payload["realized_savings"] == Decimal("60.0000")
        assert payload["realized_savings_monthly"] is not None
        assert payload["realized_savings_monthly"] > 0

    @pytest.mark.asyncio
    async def test_negative_savings_preserved(self, service):
        approval = _make_approval()
        service.cost_repo.list_all_by_date_range = AsyncMock(return_value=_cost_rows(10))
        service.correlation_service.get_correlation = AsyncMock(
            side_effect=[
                MagicMock(resources=[_correlated("40.00")]),
                MagicMock(resources=[_correlated("100.00")]),
            ]
        )

        with patch("app.services.savings_measurement_service.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, tzinfo=timezone.utc)
            mock_dt.fromisoformat = datetime.fromisoformat
            payload = await service._build_measurement_payload(
                _USER_ID,
                approval,
                "ec2",
            )

        assert payload["measurement_status"] == SavingsMeasurementStatus.MEASURED
        assert payload["realized_savings"] == Decimal("-60.0000")

    @pytest.mark.asyncio
    async def test_zero_savings(self, service):
        approval = _make_approval()
        service.cost_repo.list_all_by_date_range = AsyncMock(return_value=_cost_rows(10))
        service.correlation_service.get_correlation = AsyncMock(
            side_effect=[
                MagicMock(resources=[_correlated("50.00")]),
                MagicMock(resources=[_correlated("50.00")]),
            ]
        )

        with patch("app.services.savings_measurement_service.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, tzinfo=timezone.utc)
            mock_dt.fromisoformat = datetime.fromisoformat
            payload = await service._build_measurement_payload(
                _USER_ID,
                approval,
                "ec2",
            )

        assert payload["measurement_status"] == SavingsMeasurementStatus.MEASURED
        assert payload["realized_savings"] == Decimal("0.0000")

    @pytest.mark.asyncio
    async def test_awaiting_data_before_observation_window(self, service):
        approval = _make_approval()
        with patch("app.services.savings_measurement_service.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 7, 16, tzinfo=timezone.utc)
            mock_dt.fromisoformat = datetime.fromisoformat
            payload = await service._build_measurement_payload(
                _USER_ID,
                approval,
                "ec2",
            )

        assert payload["measurement_status"] == SavingsMeasurementStatus.AWAITING_DATA
        assert payload.get("realized_savings") is None

    @pytest.mark.asyncio
    async def test_insufficient_data_not_zero(self, service):
        approval = _make_approval()
        service.cost_repo.list_all_by_date_range = AsyncMock(return_value=[])
        service.correlation_service.get_correlation = AsyncMock(
            return_value=MagicMock(resources=[]),
        )

        with patch("app.services.savings_measurement_service.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 8, 10, tzinfo=timezone.utc)
            mock_dt.fromisoformat = datetime.fromisoformat
            payload = await service._build_measurement_payload(
                _USER_ID,
                approval,
                "ec2",
            )

        assert payload["measurement_status"] == SavingsMeasurementStatus.INSUFFICIENT_DATA
        assert payload.get("realized_savings") is None
        assert payload.get("observation_cost") is None


class TestIdempotency:
    @pytest.mark.asyncio
    async def test_upsert_by_approval_request_id(self, service):
        approval = _make_approval(rule_id="s3_lifecycle_opportunity", resource_type="s3:bucket")
        captured = {}

        async def _upsert(data):
            captured["approval_request_id"] = data["approval_request_id"]
            return MagicMock(**data, id=99)

        service.measurement_repo.upsert = AsyncMock(side_effect=_upsert)
        await service._compute_and_upsert(_USER_ID, approval)
        await service._compute_and_upsert(_USER_ID, approval)
        assert service.measurement_repo.upsert.await_count == 2
        assert captured["approval_request_id"] == 1


class TestAccountIsolation:
    @pytest.mark.asyncio
    async def test_unauthorized_approval_access(self, service):
        service.approval_repo.get_by_id = AsyncMock(return_value=_make_approval())
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)
        with pytest.raises(HTTPException) as exc:
            await service.measure_for_approval(_USER_ID, 1)
        assert exc.value.status_code == 403


class TestEstimatedImmutable:
    @pytest.mark.asyncio
    async def test_estimated_savings_copied_not_overwritten(self, service):
        approval = _make_approval(
            estimated_savings=Decimal("42.50"),
            rule_id="s3_lifecycle_opportunity",
            resource_type="s3:bucket",
        )
        service.measurement_repo.upsert = AsyncMock(side_effect=lambda d: MagicMock(**d, id=1))
        row = await service._compute_and_upsert(_USER_ID, approval)
        assert row.estimated_savings == Decimal("42.50")
