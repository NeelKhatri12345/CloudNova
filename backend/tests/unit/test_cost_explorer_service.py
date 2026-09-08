"""
Unit tests for CostExplorerService (business-logic layer).

Mocks CostExplorerIntegration.get_cost_and_usage — no real AWS calls.
"""
from __future__ import annotations

from datetime import date, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest
from datetime import datetime

from app.integrations.aws.exceptions import AWSPermissionError
from app.schemas.cost_explorer import CostMetric, DateRange
from app.services.cost_explorer_service import CostExplorerService

_ACCOUNT_ID = "123456789012"
_ROLE_ARN = f"arn:aws:iam::{_ACCOUNT_ID}:role/CloudNovaReader"


def _results_by_time(
    start: str,
    groups: List[tuple[str, str, str]],
    estimated: bool = False,
) -> Dict[str, Any]:
    """Build a synthetic CE ResultsByTime entry grouped by SERVICE."""
    end = (date.fromisoformat(start) + timedelta(days=1)).isoformat()
    return {
        "TimePeriod": {"Start": start, "End": end},
        "Estimated": estimated,
        "Groups": [
            {
                "Keys": [service],
                "Metrics": {
                    CostMetric.UNBLENDED_COST.value: {
                        "Amount": amount,
                        "Unit": unit,
                    }
                },
            }
            for service, amount, unit in groups
        ],
    }


def _make_service() -> CostExplorerService:
    return CostExplorerService(
        aws_account_id=_ACCOUNT_ID,
        role_arn=_ROLE_ARN,
    )


class TestGetDailyServiceCost:
    def test_defaults_to_last_30_days(self):
        service = _make_service()
        today = datetime.now(timezone.utc).date()
        expected_start = today - timedelta(days=30)

        raw = [
            _results_by_time(
                expected_start.isoformat(),
                [("Amazon EC2", "10.00", "USD")],
            )
        ]
        service._integration.get_cost_and_usage = MagicMock(return_value=raw)

        report = service.get_daily_service_cost()

        assert report.date_range.start == expected_start
        assert report.date_range.end == today
        assert report.metric == CostMetric.UNBLENDED_COST
        call_kwargs = service._integration.get_cost_and_usage.call_args.kwargs
        assert call_kwargs["granularity"] == "DAILY"
        assert call_kwargs["metrics"] == ["UnblendedCost"]
        assert call_kwargs["group_by"] == [{"Type": "DIMENSION", "Key": "SERVICE"}]

    def test_returns_normalized_date_service_amount_currency(self):
        service = _make_service()
        dr = DateRange(start=date(2026, 7, 1), end=date(2026, 7, 3))
        raw = [
            _results_by_time(
                "2026-07-01",
                [("Amazon EC2", "12.50", "USD"), ("Amazon S3", "1.25", "USD")],
            ),
            _results_by_time(
                "2026-07-02",
                [("AWS Lambda", "0.50", "USD")],
            ),
        ]
        service._integration.get_cost_and_usage = MagicMock(return_value=raw)

        report = service.get_daily_service_cost(date_range=dr)

        assert len(report.records) == 3
        ec2 = next(r for r in report.records if r.service == "Amazon EC2")
        assert ec2.usage_date == date(2026, 7, 1)
        assert ec2.amount == Decimal("12.50")
        assert ec2.currency == "USD"

        lambda_row = next(r for r in report.records if r.service == "AWS Lambda")
        assert lambda_row.usage_date == date(2026, 7, 2)
        assert lambda_row.amount == Decimal("0.50")

        assert report.total.amount == Decimal("14.25")
        assert report.currency == "USD"
        assert report.aws_account_id == _ACCOUNT_ID

    def test_pagination_merges_multiple_pages(self):
        service = _make_service()
        dr = DateRange(start=date(2026, 7, 1), end=date(2026, 7, 4))
        # Integration flattens pages; simulate two days returned together
        raw = [
            _results_by_time("2026-07-01", [("Amazon EC2", "5.00", "USD")]),
            _results_by_time("2026-07-02", [("Amazon EC2", "6.00", "USD")]),
            _results_by_time("2026-07-03", [("Amazon RDS", "3.00", "USD")]),
        ]
        service._integration.get_cost_and_usage = MagicMock(return_value=raw)

        report = service.get_daily_service_cost(date_range=dr)

        assert len(report.records) == 3
        assert report.total.amount == Decimal("14.00")

    def test_empty_response_is_valid_zero_not_an_error(self):
        service = _make_service()
        dr = DateRange(start=date(2026, 7, 1), end=date(2026, 7, 2))
        service._integration.get_cost_and_usage = MagicMock(return_value=[])

        report = service.get_daily_service_cost(date_range=dr)

        assert report.records == []
        assert report.total.amount == Decimal("0")
        assert report.currency == "USD"

    def test_permission_error_propagates(self):
        service = _make_service()
        dr = DateRange(start=date(2026, 7, 1), end=date(2026, 7, 2))
        service._integration.get_cost_and_usage = MagicMock(
            side_effect=AWSPermissionError(
                "Access denied",
                service="ce",
                operation="get_cost_and_usage",
                aws_error_code="AccessDenied",
            )
        )

        with pytest.raises(AWSPermissionError):
            service.get_daily_service_cost(date_range=dr)

    def test_uses_assume_role_integration(self):
        service = _make_service()
        assert service._integration.assume_role_config is not None
        assert service._integration.assume_role_config.role_arn == _ROLE_ARN
        assert service._integration.session_config.region_name == "us-east-1"
