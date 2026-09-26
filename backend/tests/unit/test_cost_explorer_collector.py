"""
Unit tests for CostExplorerCollector.

Strategy
--------
All tests mock ``CostExplorerIntegration.get_cost_and_usage`` so no real AWS
calls are made.  The throttle / retry tests additionally mock
``CostExplorerIntegration._call_with_retry`` at the boto3 client level to
simulate ``ClientError`` responses without needing a real CE endpoint.

Run with::

    pytest tests/unit/test_cost_explorer_collector.py -v
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List
from unittest import TestCase
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from app.integrations.aws.client_factory import AWSClientFactory
from app.integrations.aws.collectors.cost_explorer import (
    CostExplorerCollector,
    _parse_amount_unit,
)
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import (
    AWSConfigurationError,
    AWSIntegrationError,
    AWSServiceUnavailableError,
)
from app.schemas.cost_explorer import (
    CostMetric,
    DailyServiceRegionCostRecord,
    DailyServiceRegionCostReport,
)

# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------

_ACCOUNT_ID = "123456789012"
_ROLE_ARN = f"arn:aws:iam::{_ACCOUNT_ID}:role/CloudNovaReader"

_START = date(2026, 7, 1)
_END = date(2026, 7, 8)  # exclusive


def _make_collector(
    raw_pages: List[List[Dict[str, Any]]],
) -> CostExplorerCollector:
    """Return a CostExplorerCollector whose integration is fully mocked.

    ``raw_pages`` is a list-of-pages, where each page is a list of
    ``ResultsByTime`` dicts that ``get_cost_and_usage`` would normally return.
    """
    collector = CostExplorerCollector(
        client_factory=MagicMock(spec=AWSClientFactory),
        assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
    )
    # Flatten pages into a single list (the integration already flattens them)
    flat = [row for page in raw_pages for row in page]
    collector._get_integration = MagicMock(
        return_value=MagicMock(
            get_cost_and_usage=MagicMock(return_value=flat),
        )
    )
    return collector


def _results_by_time(
    start: str,
    end: str,
    groups: List[tuple],  # [(service, region, amount_str, unit_str)]
    estimated: bool = False,
) -> Dict[str, Any]:
    """Build a synthetic CE ``ResultsByTime`` entry."""
    return {
        "TimePeriod": {"Start": start, "End": end},
        "Estimated": estimated,
        "Groups": [
            {
                "Keys": [svc, reg],
                "Metrics": {
                    CostMetric.UNBLENDED_COST.value: {
                        "Amount": amt,
                        "Unit": unit,
                    }
                },
            }
            for svc, reg, amt, unit in groups
        ],
    }


# ---------------------------------------------------------------------------
# parse_amount_unit
# ---------------------------------------------------------------------------


class TestParseAmountUnit(TestCase):
    def test_parses_normal_block(self):
        amount, unit = _parse_amount_unit({"Amount": "12.50", "Unit": "USD"})
        self.assertEqual(amount, Decimal("12.50"))
        self.assertEqual(unit, "USD")

    def test_defaults_to_zero_on_missing_amount(self):
        amount, unit = _parse_amount_unit({"Unit": "USD"})
        self.assertEqual(amount, Decimal("0"))

    def test_defaults_unit_to_usd(self):
        _, unit = _parse_amount_unit({"Amount": "5.00"})
        self.assertEqual(unit, "USD")

    def test_handles_empty_block(self):
        amount, unit = _parse_amount_unit({})
        self.assertEqual(amount, Decimal("0"))
        self.assertEqual(unit, "USD")

    def test_handles_invalid_amount_string(self):
        amount, unit = _parse_amount_unit({"Amount": "N/A", "Unit": "USD"})
        self.assertEqual(amount, Decimal("0"))


# ---------------------------------------------------------------------------
# Date validation
# ---------------------------------------------------------------------------


class TestDateValidation(TestCase):
    def _make_bare_collector(self) -> CostExplorerCollector:
        return CostExplorerCollector(
            client_factory=MagicMock(spec=AWSClientFactory),
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        )

    def test_raises_value_error_when_start_equals_end(self):
        collector = self._make_bare_collector()
        with self.assertRaises(ValueError, msg="start >= end should raise"):
            collector.collect(_ACCOUNT_ID, _START, _START)

    def test_raises_value_error_when_start_after_end(self):
        collector = self._make_bare_collector()
        with self.assertRaises(ValueError):
            collector.collect(_ACCOUNT_ID, _END, _START)

    def test_raises_aws_configuration_error_when_date_too_old(self):
        collector = self._make_bare_collector()
        ancient = date(2020, 1, 1)
        with self.assertRaises(AWSConfigurationError):
            collector.collect(_ACCOUNT_ID, ancient, ancient + timedelta(days=1))

    def test_valid_date_range_does_not_raise(self):
        """No exception should be raised during validation for a normal range."""
        collector = _make_collector([[]])  # empty data, valid range
        # Should not raise
        report = collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertIsInstance(report, DailyServiceRegionCostReport)


# ---------------------------------------------------------------------------
# Happy path — single page
# ---------------------------------------------------------------------------


class TestCollectSinglePage(TestCase):
    def setUp(self):
        self.raw = [
            _results_by_time(
                "2026-07-01",
                "2026-07-02",
                [
                    ("Amazon EC2", "us-east-1", "5.00", "USD"),
                    ("Amazon S3", "us-east-1", "1.25", "USD"),
                    ("Amazon RDS", "eu-west-1", "3.50", "USD"),
                ],
            ),
            _results_by_time(
                "2026-07-02",
                "2026-07-03",
                [
                    ("Amazon EC2", "us-east-1", "4.80", "USD"),
                ],
            ),
        ]
        self.collector = _make_collector([self.raw])

    def test_returns_correct_type(self):
        report = self.collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertIsInstance(report, DailyServiceRegionCostReport)

    def test_report_metadata(self):
        report = self.collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertEqual(report.aws_account_id, _ACCOUNT_ID)
        self.assertEqual(report.start_date, _START)
        self.assertEqual(report.end_date, _END)
        self.assertEqual(report.metric, CostMetric.UNBLENDED_COST.value)
        self.assertEqual(report.currency, "USD")

    def test_record_count(self):
        report = self.collector.collect(_ACCOUNT_ID, _START, _END)
        # 3 groups on day 1 + 1 group on day 2
        self.assertEqual(len(report.records), 4)

    def test_records_are_correct_type(self):
        report = self.collector.collect(_ACCOUNT_ID, _START, _END)
        for rec in report.records:
            self.assertIsInstance(rec, DailyServiceRegionCostRecord)

    def test_grand_total(self):
        report = self.collector.collect(_ACCOUNT_ID, _START, _END)
        expected = Decimal("5.00") + Decimal("1.25") + Decimal("3.50") + Decimal("4.80")
        self.assertEqual(report.total.amount, expected)

    def test_first_record_fields(self):
        report = self.collector.collect(_ACCOUNT_ID, _START, _END)
        rec = report.records[0]
        self.assertEqual(rec.aws_account_id, _ACCOUNT_ID)
        self.assertEqual(rec.usage_date, date(2026, 7, 1))
        self.assertEqual(rec.service, "Amazon EC2")
        self.assertEqual(rec.region, "us-east-1")
        self.assertEqual(rec.amount, Decimal("5.00"))
        self.assertEqual(rec.currency, "USD")
        self.assertFalse(rec.estimated)

    def test_estimated_flag_is_propagated(self):
        raw_with_estimate = [
            _results_by_time(
                "2026-07-07",
                "2026-07-08",
                [("AWS Lambda", "us-west-2", "0.50", "USD")],
                estimated=True,
            )
        ]
        collector = _make_collector([raw_with_estimate])
        report = collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertTrue(report.records[0].estimated)


# ---------------------------------------------------------------------------
# Happy path — global services (empty region)
# ---------------------------------------------------------------------------


class TestGlobalServices(TestCase):
    def test_global_service_region_is_empty_string(self):
        """CE returns an empty string for globally-scoped services like Support."""
        raw = [
            _results_by_time(
                "2026-07-01",
                "2026-07-02",
                [("AWS Support (Developer)", "", "10.00", "USD")],
            )
        ]
        collector = _make_collector([raw])
        report = collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertEqual(len(report.records), 1)
        self.assertEqual(report.records[0].region, "")
        self.assertEqual(report.records[0].service, "AWS Support (Developer)")


# ---------------------------------------------------------------------------
# Empty response
# ---------------------------------------------------------------------------


class TestEmptyResponse(TestCase):
    def test_empty_groups_returns_zero_total(self):
        raw = [
            {
                "TimePeriod": {"Start": "2026-07-01", "End": "2026-07-02"},
                "Estimated": False,
                "Groups": [],
            }
        ]
        collector = _make_collector([raw])
        report = collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertEqual(len(report.records), 0)
        self.assertEqual(report.total.amount, Decimal("0"))

    def test_completely_empty_pages_returns_zero_total(self):
        collector = _make_collector([[]])
        report = collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertEqual(len(report.records), 0)
        self.assertEqual(report.total.amount, Decimal("0"))


# ---------------------------------------------------------------------------
# Pagination — integration already handles NextPageToken; the collector
# receives a flat list.  We test that multiple synthetic "pages" are merged.
# ---------------------------------------------------------------------------


class TestPagination(TestCase):
    def test_records_from_two_pages_are_merged(self):
        page1 = [
            _results_by_time(
                "2026-07-01",
                "2026-07-02",
                [("Amazon EC2", "us-east-1", "10.00", "USD")],
            )
        ]
        page2 = [
            _results_by_time(
                "2026-07-02",
                "2026-07-03",
                [("Amazon S3", "ap-southeast-1", "2.00", "USD")],
            )
        ]
        # _make_collector flattens the pages as the integration would
        collector = _make_collector([page1, page2])
        report = collector.collect(_ACCOUNT_ID, _START, _END)

        self.assertEqual(len(report.records), 2)
        self.assertEqual(report.total.amount, Decimal("12.00"))
        services = {r.service for r in report.records}
        self.assertIn("Amazon EC2", services)
        self.assertIn("Amazon S3", services)

    def test_many_days_across_multiple_pages(self):
        pages = [
            [
                _results_by_time(
                    f"2026-07-0{d}",
                    f"2026-07-0{d+1}",
                    [("Amazon EC2", "us-east-1", "1.00", "USD")],
                )
            ]
            for d in range(1, 7)  # 6 days
        ]
        collector = _make_collector(pages)
        report = collector.collect(_ACCOUNT_ID, _START, _END)
        self.assertEqual(len(report.records), 6)
        self.assertEqual(report.total.amount, Decimal("6.00"))


# ---------------------------------------------------------------------------
# Custom metric
# ---------------------------------------------------------------------------


class TestCustomMetric(TestCase):
    def test_blended_cost_metric_is_used(self):
        """Collector should pass the chosen metric to the integration."""
        collector = CostExplorerCollector(
            client_factory=MagicMock(spec=AWSClientFactory),
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        )
        mock_integration = MagicMock()
        mock_integration.get_cost_and_usage.return_value = []
        collector._get_integration = MagicMock(return_value=mock_integration)

        collector.collect(
            _ACCOUNT_ID,
            _START,
            _END,
            metric=CostMetric.BLENDED_COST,
        )

        mock_integration.get_cost_and_usage.assert_called_once_with(
            start=_START.strftime("%Y-%m-%d"),
            end=_END.strftime("%Y-%m-%d"),
            granularity="DAILY",
            metrics=[CostMetric.BLENDED_COST.value],
            group_by=[
                {"Type": "DIMENSION", "Key": "SERVICE"},
                {"Type": "DIMENSION", "Key": "REGION"},
            ],
        )


# ---------------------------------------------------------------------------
# CE region is always us-east-1
# ---------------------------------------------------------------------------


class TestCERegionPinning(TestCase):
    def test_session_config_region_overridden_to_us_east_1(self):
        """Even if a different region is passed, CE must use us-east-1."""
        session_cfg = AWSSessionConfig(region_name="ap-southeast-1")
        collector = CostExplorerCollector(
            client_factory=MagicMock(spec=AWSClientFactory),
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
            session_config=session_cfg,
        )
        self.assertEqual(collector._session_config.region_name, "us-east-1")


# ---------------------------------------------------------------------------
# Throttling / retry
# ---------------------------------------------------------------------------


class TestThrottlingAndRetry(TestCase):
    """
    Test that the ``CostExplorerIntegration._call_with_retry`` layer
    handles throttle errors by retrying with back-off.

    We test this by exercising the integration layer directly with a mocked
    boto3 CE client.
    """

    def _make_client_error(self, code: str) -> ClientError:
        return ClientError(
            error_response={"Error": {"Code": code, "Message": "Too many requests"}},
            operation_name="GetCostAndUsage",
        )

    @patch("time.sleep", return_value=None)  # don't actually sleep in tests
    def test_throttle_on_first_call_then_success(self, mock_sleep):
        """Integration should retry once on ThrottlingException and succeed."""
        from app.integrations.aws.services.cost_explorer import CostExplorerIntegration

        mock_ce_client = MagicMock()
        mock_ce_client.get_cost_and_usage.side_effect = [
            self._make_client_error("ThrottlingException"),
            # Second call succeeds
            {
                "ResultsByTime": [
                    _results_by_time(
                        "2026-07-01",
                        "2026-07-02",
                        [("Amazon EC2", "us-east-1", "1.00", "USD")],
                    )
                ]
                # no NextPageToken → single page
            },
        ]

        mock_factory = MagicMock(spec=AWSClientFactory)
        # re-raise
        mock_factory.handle_client_error.side_effect = lambda exc, **kw: (_ for _ in ()).throw(exc)

        integration = CostExplorerIntegration(mock_factory)
        # Inject mock CE client directly
        integration._clients["ce:us-east-1"] = mock_ce_client

        results = integration.get_cost_and_usage(
            start="2026-07-01",
            end="2026-07-02",
            granularity="DAILY",
            metrics=["UnblendedCost"],
            group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}],
        )

        self.assertEqual(len(results), 1)
        # sleep was called once for the back-off between attempts
        mock_sleep.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_throttle_exhausts_retries_raises_service_unavailable(self, mock_sleep):
        """After all retries are exhausted, AWSServiceUnavailableError is raised."""
        from app.integrations.aws.services.cost_explorer import CostExplorerIntegration

        throttle_exc = self._make_client_error("ThrottlingException")

        mock_ce_client = MagicMock()
        # Always throttle → every attempt fails
        mock_ce_client.get_cost_and_usage.side_effect = throttle_exc

        mock_factory = MagicMock(spec=AWSClientFactory)

        # Make handle_client_error raise AWSServiceUnavailableError for throttles
        def _handle(exc, **kw):
            from app.integrations.aws.exceptions import AWSServiceUnavailableError

            raise AWSServiceUnavailableError(
                "throttled",
                service="ce",
                operation="get_cost_and_usage",
                aws_error_code="ThrottlingException",
            ) from exc

        mock_factory.handle_client_error.side_effect = _handle

        integration = CostExplorerIntegration(mock_factory)
        integration._clients["ce:us-east-1"] = mock_ce_client

        with self.assertRaises(AWSServiceUnavailableError):
            integration.get_cost_and_usage(
                start="2026-07-01",
                end="2026-07-02",
                granularity="DAILY",
                metrics=["UnblendedCost"],
            )


# ---------------------------------------------------------------------------
# Structured error propagation
# ---------------------------------------------------------------------------


class TestStructuredErrors(TestCase):
    def test_aws_integration_error_is_propagated(self):
        """AWSIntegrationError from the integration layer must reach callers."""
        collector = CostExplorerCollector(
            client_factory=MagicMock(spec=AWSClientFactory),
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        )
        mock_integration = MagicMock()
        mock_integration.get_cost_and_usage.side_effect = AWSIntegrationError(
            "Access denied",
            service="ce",
            operation="get_cost_and_usage",
            aws_error_code="AccessDeniedException",
        )
        collector._get_integration = MagicMock(return_value=mock_integration)

        with self.assertRaises(AWSIntegrationError) as ctx:
            collector.collect(_ACCOUNT_ID, _START, _END)

        exc = ctx.exception
        self.assertEqual(exc.service, "ce")
        self.assertEqual(exc.operation, "get_cost_and_usage")
        self.assertEqual(exc.aws_error_code, "AccessDeniedException")

    def test_unexpected_error_is_wrapped_in_aws_integration_error(self):
        """Any non-AWSIntegrationError from the integration must be wrapped."""
        collector = CostExplorerCollector(
            client_factory=MagicMock(spec=AWSClientFactory),
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        )
        mock_integration = MagicMock()
        mock_integration.get_cost_and_usage.side_effect = RuntimeError("unexpected")
        collector._get_integration = MagicMock(return_value=mock_integration)

        with self.assertRaises(AWSIntegrationError):
            collector.collect(_ACCOUNT_ID, _START, _END)

    def test_error_contains_service_and_operation(self):
        """Wrapped errors must set service='ce' and operation='get_cost_and_usage'."""
        collector = CostExplorerCollector(
            client_factory=MagicMock(spec=AWSClientFactory),
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        )
        mock_integration = MagicMock()
        mock_integration.get_cost_and_usage.side_effect = ConnectionError("network")
        collector._get_integration = MagicMock(return_value=mock_integration)

        with self.assertRaises(AWSIntegrationError) as ctx:
            collector.collect(_ACCOUNT_ID, _START, _END)

        self.assertEqual(ctx.exception.service, "ce")
        self.assertEqual(ctx.exception.operation, "get_cost_and_usage")


# ---------------------------------------------------------------------------
# Integration laziness
# ---------------------------------------------------------------------------


class TestLazyIntegration(TestCase):
    def test_integration_is_not_created_until_collect_is_called(self):
        """AWSClientFactory.create_client must not be called at __init__ time."""
        mock_factory = MagicMock(spec=AWSClientFactory)
        _ = CostExplorerCollector(
            client_factory=mock_factory,
            assume_role_config=AWSAssumeRoleConfig(role_arn=_ROLE_ARN),
        )
        mock_factory.create_client.assert_not_called()

    def test_integration_is_reused_across_collect_calls(self):
        """The same integration instance must be reused across multiple collects."""
        raw = [
            _results_by_time(
                "2026-07-01",
                "2026-07-02",
                [("Amazon EC2", "us-east-1", "1.00", "USD")],
            )
        ]
        collector = _make_collector([raw])
        # Call twice
        collector.collect(_ACCOUNT_ID, _START, _END)
        collector.collect(_ACCOUNT_ID, _START, _END)
        # _get_integration is a mock that returns the same mock integration;
        # get_cost_and_usage should have been called twice (once per collect)
        integration = collector._get_integration()
        self.assertEqual(integration.get_cost_and_usage.call_count, 2)


# ---------------------------------------------------------------------------
# Multiple accounts (collect called with different account IDs)
# ---------------------------------------------------------------------------


class TestMultipleAccounts(TestCase):
    def test_aws_account_id_is_attributed_correctly(self):
        """Each record must carry the aws_account_id supplied to collect()."""
        raw = [
            _results_by_time(
                "2026-07-01",
                "2026-07-02",
                [("Amazon EC2", "us-east-1", "1.00", "USD")],
            )
        ]
        account_a, account_b = "111111111111", "222222222222"

        collector_a = _make_collector([raw])
        collector_b = _make_collector([raw])

        report_a = collector_a.collect(account_a, _START, _END)
        report_b = collector_b.collect(account_b, _START, _END)

        self.assertEqual(report_a.aws_account_id, account_a)
        self.assertEqual(report_b.aws_account_id, account_b)
        self.assertEqual(report_a.records[0].aws_account_id, account_a)
        self.assertEqual(report_b.records[0].aws_account_id, account_b)
