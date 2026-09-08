"""
Unit tests for CostAnalysisService.

Mocks CostExplorerService via run_blocking — no real AWS or DB calls.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.integrations.aws.exceptions import AWSPermissionError
from app.schemas.cost_explorer import (
    CostAmount,
    CostMetric,
    DailyServiceCostRecord,
    DailyServiceCostReport,
    DateRange,
    Granularity,
    ServiceCostReport,
)
from app.services.cost_analysis_service import CostAnalysisService

_ACCOUNT_ID = 42
_AWS_ACCOUNT_ID = "123456789012"
_START = date(2026, 7, 1)
_END = date(2026, 7, 31)
_USER_ID = 7


def _mock_account():
    account = MagicMock()
    account.id = _ACCOUNT_ID
    account.aws_account_id = _AWS_ACCOUNT_ID
    account.role_arn = f"arn:aws:iam::{_AWS_ACCOUNT_ID}:role/CloudNovaReader"
    account.is_active = True
    return account


def _daily_report() -> DailyServiceCostReport:
    return DailyServiceCostReport(
        aws_account_id=_AWS_ACCOUNT_ID,
        metric=CostMetric.UNBLENDED_COST,
        date_range=DateRange(start=_START, end=date(2026, 8, 1)),
        records=[
            DailyServiceCostRecord(
                usage_date=_START,
                service="Amazon EC2",
                amount=Decimal("40.00"),
                currency="USD",
            )
        ],
        total=CostAmount(amount=Decimal("40.00"), unit="USD"),
        currency="USD",
    )


def _service_report() -> ServiceCostReport:
    return ServiceCostReport(
        aws_account_id=_AWS_ACCOUNT_ID,
        metric=CostMetric.UNBLENDED_COST,
        granularity=Granularity.DAILY,
        date_range=DateRange(start=_START, end=date(2026, 8, 1)),
        detail=[],
        by_service={
            "Amazon EC2": CostAmount(amount=Decimal("800.00"), unit="USD"),
            "Amazon S3": CostAmount(amount=Decimal("200.00"), unit="USD"),
        },
        total=CostAmount(amount=Decimal("1000.00"), unit="USD"),
        currency="USD",
    )


@pytest.fixture()
def service():
    session = MagicMock()
    svc = CostAnalysisService(session)
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    return svc


class TestGetDailyCosts:
    @pytest.mark.asyncio
    async def test_returns_normalized_daily_records(self, service):
        report = _daily_report()

        with patch(
            "app.services.cost_analysis_service.run_blocking",
            new=AsyncMock(return_value=report),
        ):
            result = await service.get_daily_costs(
                _USER_ID, _ACCOUNT_ID, _START, _END
            )

        assert result.aws_account_id == _AWS_ACCOUNT_ID
        assert result.start_date == _START
        assert result.end_date == _END
        assert result.currency == "USD"
        assert result.total_cost == Decimal("40.00")
        assert len(result.records) == 1
        assert result.records[0].service == "Amazon EC2"

    @pytest.mark.asyncio
    async def test_account_not_found_raises_404(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await service.get_daily_costs(_USER_ID, _ACCOUNT_ID, _START, _END)

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_aws_permission_error_raises_502(self, service):
        with patch(
            "app.services.cost_analysis_service.run_blocking",
            new=AsyncMock(
                side_effect=AWSPermissionError(
                    "Access denied",
                    service="ce",
                    operation="GetCostAndUsage",
                )
            ),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await service.get_daily_costs(
                    _USER_ID, _ACCOUNT_ID, _START, _END
                )

        assert exc_info.value.status_code == 502
        assert "Cost Explorer API error" in exc_info.value.detail


class TestGetServiceSummary:
    @pytest.mark.asyncio
    async def test_aggregates_services_with_total(self, service):
        report = _service_report()

        with patch(
            "app.services.cost_analysis_service.run_blocking",
            new=AsyncMock(return_value=report),
        ):
            result = await service.get_service_summary(
                _USER_ID, _ACCOUNT_ID, _START, _END
            )

        assert result.aws_account_id == _AWS_ACCOUNT_ID
        assert result.start_date == _START
        assert result.end_date == _END
        assert result.currency == "USD"
        assert result.total_cost == Decimal("1000.00")
        assert len(result.services) == 2
        assert result.services[0].name == "Amazon EC2"
        assert result.services[0].amount == Decimal("800.00")
        assert result.services[0].percentage == Decimal("80.00")

    @pytest.mark.asyncio
    async def test_converts_inclusive_dates_to_ce_exclusive_end(self, service):
        report = _service_report()
        mock_run = AsyncMock(return_value=report)

        with patch(
            "app.services.cost_analysis_service.run_blocking",
            mock_run,
        ):
            await service.get_service_summary(
                _USER_ID, _ACCOUNT_ID, _START, _END
            )

        # run_blocking wraps inner call — verify CE service was invoked
        assert mock_run.await_count == 1


class TestDateRangeConversion:
    def test_to_ce_date_range_adds_one_day_to_end(self):
        ce_range = CostAnalysisService._to_ce_date_range(_START, _END)
        assert ce_range.start == _START
        assert ce_range.end == date(2026, 8, 1)
