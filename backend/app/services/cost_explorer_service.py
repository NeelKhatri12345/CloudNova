"""
CostExplorerService — business-logic layer for AWS cost queries.

Responsibilities
----------------
* Build AssumeRole credentials for the target account using the shared
  ``AWSClientFactory`` / ``AWSSessionManager`` (no direct boto3 calls here).
* Delegate raw CE API calls to ``CostExplorerIntegration``.
* Map raw CE ``ResultsByTime`` records to typed Pydantic DTOs.
* Validate date ranges and surface meaningful errors.
* Aggregate cross-period totals and ``by_service`` / ``by_region`` maps.

Non-goals
---------
* Does NOT persist data.
* Does NOT expose HTTP endpoints.
* Does NOT operate on the database.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

from app.core.logging import get_logger
from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSSessionConfig,
    AWSSessionManager,
)
from app.integrations.aws.services.cost_explorer import CostExplorerIntegration
from app.schemas.cost_explorer import (
    CostAmount,
    CostMetric,
    CostQueryParams,
    DailyCostPoint,
    DailyCostReport,
    DailyServiceCostRecord,
    DailyServiceCostReport,
    DateRange,
    Granularity,
    MonthlyCostPoint,
    MonthlyCostReport,
    RegionCostEntry,
    RegionCostReport,
    ServiceCostEntry,
    ServiceCostReport,
    TimePeriod,
)

logger = get_logger(__name__)

# Dimension keys used in CE GroupBy calls
_DIM_SERVICE = "SERVICE"
_DIM_REGION = "REGION"
_CE_REGION = "us-east-1"  # CE is global / us-east-1 only


class CostExplorerService:
    """Application-level service that surfaces cost data as typed DTOs.

    Usage example::

        from app.integrations.aws import AWSClientFactory, AWSSessionManager
        from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig

        svc = CostExplorerService(
            aws_account_id="123456789012",
            role_arn="arn:aws:iam::123456789012:role/CloudNovaReader",
        )

        params = CostQueryParams.last_n_days(30)
        report = svc.get_daily_cost(params)
        print(report.total)  # CostAmount(amount=Decimal('42.37'), unit='USD')
    """

    def __init__(
        self,
        aws_account_id: str,
        role_arn: str,
        *,
        session_manager: Optional[AWSSessionManager] = None,
        client_factory: Optional[AWSClientFactory] = None,
        role_session_name: str = "CloudNova-CostExplorer",
        session_duration_seconds: int = 3600,
    ) -> None:
        """
        Args:
            aws_account_id:        12-digit AWS account ID (used for report attribution).
            role_arn:              IAM role ARN to assume for all CE API calls.
            session_manager:       Optional shared ``AWSSessionManager`` instance.
            client_factory:        Optional shared ``AWSClientFactory`` instance.
            role_session_name:     STS session name used when assuming the role.
            session_duration_seconds: Duration for the assumed-role session (900–43200 s).
        """
        self._aws_account_id = aws_account_id
        self._role_arn = role_arn

        _sm = session_manager or AWSSessionManager()
        self._client_factory = client_factory or AWSClientFactory(_sm)

        self._assume_cfg = AWSAssumeRoleConfig(
            role_arn=role_arn,
            role_session_name=role_session_name,
            duration_seconds=session_duration_seconds,
        )
        # CE is always pinned to us-east-1
        self._session_cfg = AWSSessionConfig(region_name=_CE_REGION)

        self._integration = CostExplorerIntegration(
            self._client_factory,
            assume_role_config=self._assume_cfg,
            session_config=self._session_cfg,
        )

    # ==================================================================
    # Public query methods
    # ==================================================================

    def get_daily_cost(
        self,
        params: Optional[CostQueryParams] = None,
        *,
        date_range: Optional[DateRange] = None,
        metric: CostMetric = CostMetric.UNBLENDED_COST,
    ) -> DailyCostReport:
        """Fetch and return daily cost data for the account.

        Either pass a ready-made ``CostQueryParams`` or supply
        ``date_range`` / ``metric`` keyword arguments.

        Returns:
            ``DailyCostReport`` with per-day data points and a grand total.

        Raises:
            ValueError:            If ``params`` is None and ``date_range`` is also None.
            AWSIntegrationError:   On any CE API failure.
        """
        params = self._resolve_params(
            params,
            date_range=date_range,
            metric=metric,
            granularity=Granularity.DAILY,
        )

        logger.info(
            "[%s] Fetching daily cost %s → %s (metric=%s)",
            self._aws_account_id,
            params.date_range.start_str,
            params.date_range.end_str,
            params.metric.value,
        )

        raw = self._integration.get_cost_and_usage(
            start=params.date_range.start_str,
            end=params.date_range.end_str,
            granularity=Granularity.DAILY.value,
            metrics=[params.metric.value],
        )

        data_points: List[DailyCostPoint] = []
        running_total = Decimal("0")
        currency = "USD"

        for entry in raw:
            period = _parse_period(entry)
            amount, unit = _extract_total(entry, params.metric.value)
            currency = unit
            running_total += amount
            data_points.append(
                DailyCostPoint(
                    period=period,
                    amount=CostAmount(amount=amount, unit=unit),
                    estimated=entry.get("Estimated", False),
                )
            )

        logger.info(
            "[%s] Daily cost: %d data points, total=%s %s",
            self._aws_account_id,
            len(data_points),
            running_total,
            currency,
        )

        return DailyCostReport(
            aws_account_id=self._aws_account_id,
            metric=params.metric,
            date_range=params.date_range,
            data_points=data_points,
            total=CostAmount(amount=running_total, unit=currency),
            currency=currency,
        )

    def get_monthly_cost(
        self,
        params: Optional[CostQueryParams] = None,
        *,
        date_range: Optional[DateRange] = None,
        metric: CostMetric = CostMetric.UNBLENDED_COST,
    ) -> MonthlyCostReport:
        """Fetch and return monthly cost data for the account.

        Returns:
            ``MonthlyCostReport`` with per-month data points and a grand total.

        Raises:
            ValueError:            If params and date_range are both None.
            AWSIntegrationError:   On any CE API failure.
        """
        params = self._resolve_params(
            params,
            date_range=date_range,
            metric=metric,
            granularity=Granularity.MONTHLY,
        )

        logger.info(
            "[%s] Fetching monthly cost %s → %s (metric=%s)",
            self._aws_account_id,
            params.date_range.start_str,
            params.date_range.end_str,
            params.metric.value,
        )

        raw = self._integration.get_cost_and_usage(
            start=params.date_range.start_str,
            end=params.date_range.end_str,
            granularity=Granularity.MONTHLY.value,
            metrics=[params.metric.value],
        )

        data_points: List[MonthlyCostPoint] = []
        running_total = Decimal("0")
        currency = "USD"

        for entry in raw:
            period = _parse_period(entry)
            amount, unit = _extract_total(entry, params.metric.value)
            currency = unit
            running_total += amount
            data_points.append(
                MonthlyCostPoint(
                    period=period,
                    amount=CostAmount(amount=amount, unit=unit),
                    estimated=entry.get("Estimated", False),
                )
            )

        logger.info(
            "[%s] Monthly cost: %d data points, total=%s %s",
            self._aws_account_id,
            len(data_points),
            running_total,
            currency,
        )

        return MonthlyCostReport(
            aws_account_id=self._aws_account_id,
            metric=params.metric,
            date_range=params.date_range,
            data_points=data_points,
            total=CostAmount(amount=running_total, unit=currency),
            currency=currency,
        )

    def get_daily_service_cost(
        self,
        params: Optional[CostQueryParams] = None,
        *,
        date_range: Optional[DateRange] = None,
        metric: CostMetric = CostMetric.UNBLENDED_COST,
    ) -> DailyServiceCostReport:
        """Fetch daily unblended cost grouped by AWS service.

        Defaults to the last 30 days when neither ``params`` nor
        ``date_range`` is supplied.

        Returns flat normalized rows: date, service, amount, currency.

        Raises:
            AWSIntegrationError: On CE API or permission failures (never swallowed).
        """
        if params is None and date_range is None:
            params = CostQueryParams.last_n_days(30, metric=metric)
        else:
            params = self._resolve_params(
                params,
                date_range=date_range,
                metric=metric,
                granularity=Granularity.DAILY,
            )

        logger.info(
            "[%s] Fetching daily service cost %s → %s (metric=%s)",
            self._aws_account_id,
            params.date_range.start_str,
            params.date_range.end_str,
            params.metric.value,
        )

        raw = self._integration.get_cost_and_usage(
            start=params.date_range.start_str,
            end=params.date_range.end_str,
            granularity=Granularity.DAILY.value,
            metrics=[params.metric.value],
            group_by=[{"Type": "DIMENSION", "Key": _DIM_SERVICE}],
        )

        records: List[DailyServiceCostRecord] = []
        running_total = Decimal("0")
        currency = "USD"

        for entry in raw:
            period = _parse_period(entry)
            estimated = entry.get("Estimated", False)
            record_date = period.start

            for group in entry.get("Groups", []):
                service_name = group.get("Keys", ["Unknown"])[0]
                amount, unit = _extract_group_amount(group, params.metric.value)
                currency = unit
                running_total += amount
                records.append(
                    DailyServiceCostRecord(
                        usage_date=record_date,
                        service=service_name,
                        amount=amount,
                        currency=unit,
                        estimated=estimated,
                    )
                )

        records.sort(key=lambda r: (r.usage_date, r.service))

        logger.info(
            "[%s] Daily service cost: %d records, total=%s %s",
            self._aws_account_id,
            len(records),
            running_total,
            currency,
        )

        return DailyServiceCostReport(
            aws_account_id=self._aws_account_id,
            metric=params.metric,
            date_range=params.date_range,
            records=records,
            total=CostAmount(amount=running_total, unit=currency),
            currency=currency,
        )

    def get_service_cost(
        self,
        params: Optional[CostQueryParams] = None,
        *,
        date_range: Optional[DateRange] = None,
        metric: CostMetric = CostMetric.UNBLENDED_COST,
        granularity: Granularity = Granularity.MONTHLY,
    ) -> ServiceCostReport:
        """Fetch cost broken down by AWS service.

        Args:
            params:      Full ``CostQueryParams`` (takes precedence if given).
            date_range:  Date range (used when ``params`` is None).
            metric:      CE cost metric.
            granularity: ``DAILY`` for per-day service breakdown, ``MONTHLY`` for
                         per-month (default).

        Returns:
            ``ServiceCostReport`` with per-(period, service) detail rows and
            a ``by_service`` dict aggregated across all periods.

        Raises:
            AWSIntegrationError: On any CE API failure.
        """
        params = self._resolve_params(
            params,
            date_range=date_range,
            metric=metric,
            granularity=granularity,
        )

        logger.info(
            "[%s] Fetching service cost %s → %s (granularity=%s, metric=%s)",
            self._aws_account_id,
            params.date_range.start_str,
            params.date_range.end_str,
            params.granularity.value,
            params.metric.value,
        )

        raw = self._integration.get_cost_and_usage(
            start=params.date_range.start_str,
            end=params.date_range.end_str,
            granularity=params.granularity.value,
            metrics=[params.metric.value],
            group_by=[{"Type": "DIMENSION", "Key": _DIM_SERVICE}],
        )

        detail: List[ServiceCostEntry] = []
        by_service: Dict[str, Decimal] = {}
        running_total = Decimal("0")
        currency = "USD"

        for entry in raw:
            period = _parse_period(entry)
            estimated = entry.get("Estimated", False)

            for group in entry.get("Groups", []):
                service_name = group.get("Keys", ["Unknown"])[0]
                amount, unit = _extract_group_amount(group, params.metric.value)
                currency = unit
                running_total += amount
                by_service[service_name] = by_service.get(service_name, Decimal("0")) + amount
                detail.append(
                    ServiceCostEntry(
                        period=period,
                        service_name=service_name,
                        amount=CostAmount(amount=amount, unit=unit),
                        estimated=estimated,
                    )
                )

        # Sort detail by (period start, descending amount) for readability
        detail.sort(key=lambda e: (e.period.start, -e.amount.amount))

        logger.info(
            "[%s] Service cost: %d services, total=%s %s",
            self._aws_account_id,
            len(by_service),
            running_total,
            currency,
        )

        return ServiceCostReport(
            aws_account_id=self._aws_account_id,
            metric=params.metric,
            granularity=params.granularity,
            date_range=params.date_range,
            detail=detail,
            by_service={
                svc: CostAmount(amount=amt, unit=currency)
                for svc, amt in sorted(by_service.items(), key=lambda x: -x[1])
            },
            total=CostAmount(amount=running_total, unit=currency),
            currency=currency,
        )

    def get_region_cost(
        self,
        params: Optional[CostQueryParams] = None,
        *,
        date_range: Optional[DateRange] = None,
        metric: CostMetric = CostMetric.UNBLENDED_COST,
        granularity: Granularity = Granularity.MONTHLY,
    ) -> RegionCostReport:
        """Fetch cost broken down by AWS region.

        Args:
            params:      Full ``CostQueryParams`` (takes precedence if given).
            date_range:  Date range (used when ``params`` is None).
            metric:      CE cost metric.
            granularity: Time granularity.

        Returns:
            ``RegionCostReport`` with per-(period, region) detail rows and
            a ``by_region`` dict aggregated across all periods.

        Raises:
            AWSIntegrationError: On any CE API failure.
        """
        params = self._resolve_params(
            params,
            date_range=date_range,
            metric=metric,
            granularity=granularity,
        )

        logger.info(
            "[%s] Fetching region cost %s → %s (granularity=%s, metric=%s)",
            self._aws_account_id,
            params.date_range.start_str,
            params.date_range.end_str,
            params.granularity.value,
            params.metric.value,
        )

        raw = self._integration.get_cost_and_usage(
            start=params.date_range.start_str,
            end=params.date_range.end_str,
            granularity=params.granularity.value,
            metrics=[params.metric.value],
            group_by=[{"Type": "DIMENSION", "Key": _DIM_REGION}],
        )

        detail: List[RegionCostEntry] = []
        by_region: Dict[str, Decimal] = {}
        running_total = Decimal("0")
        currency = "USD"

        for entry in raw:
            period = _parse_period(entry)
            estimated = entry.get("Estimated", False)

            for group in entry.get("Groups", []):
                region_name = group.get("Keys", ["Unknown"])[0]
                amount, unit = _extract_group_amount(group, params.metric.value)
                currency = unit
                running_total += amount
                by_region[region_name] = by_region.get(region_name, Decimal("0")) + amount
                detail.append(
                    RegionCostEntry(
                        period=period,
                        region=region_name,
                        amount=CostAmount(amount=amount, unit=unit),
                        estimated=estimated,
                    )
                )

        detail.sort(key=lambda e: (e.period.start, -e.amount.amount))

        logger.info(
            "[%s] Region cost: %d regions, total=%s %s",
            self._aws_account_id,
            len(by_region),
            running_total,
            currency,
        )

        return RegionCostReport(
            aws_account_id=self._aws_account_id,
            metric=params.metric,
            granularity=params.granularity,
            date_range=params.date_range,
            detail=detail,
            by_region={
                reg: CostAmount(amount=amt, unit=currency)
                for reg, amt in sorted(by_region.items(), key=lambda x: -x[1])
            },
            total=CostAmount(amount=running_total, unit=currency),
            currency=currency,
        )

    # ==================================================================
    # Internal helpers
    # ==================================================================

    @staticmethod
    def _resolve_params(
        params: Optional[CostQueryParams],
        *,
        date_range: Optional[DateRange],
        metric: CostMetric,
        granularity: Granularity,
    ) -> CostQueryParams:
        """Return ``params`` if provided, otherwise construct one from kwargs."""
        if params is not None:
            return params
        if date_range is None:
            raise ValueError("Either 'params' or 'date_range' must be supplied.")
        return CostQueryParams(
            date_range=date_range,
            granularity=granularity,
            metric=metric,
        )


# ===========================================================================
# Module-level parsing utilities
# ===========================================================================


def _parse_period(entry: dict) -> TimePeriod:
    """Extract TimePeriod from a CE ResultsByTime entry."""
    tp = entry.get("TimePeriod", {})
    return TimePeriod(start=tp.get("Start", ""), end=tp.get("End", ""))


def _extract_total(entry: dict, metric_key: str) -> Tuple[Decimal, str]:
    """Extract the total amount and unit from an ungrouped ResultsByTime entry."""
    total_block = entry.get("Total", {}).get(metric_key, {})
    return _parse_amount_unit(total_block)


def _extract_group_amount(group: dict, metric_key: str) -> Tuple[Decimal, str]:
    """Extract amount and unit from a single Group within a ResultsByTime entry."""
    metrics_block = group.get("Metrics", {}).get(metric_key, {})
    return _parse_amount_unit(metrics_block)


def _parse_amount_unit(block: dict) -> Tuple[Decimal, str]:
    """Parse ``{"Amount": "1.23", "Unit": "USD"}`` → ``(Decimal('1.23'), 'USD')``."""
    try:
        amount = Decimal(block.get("Amount", "0"))
    except InvalidOperation:
        amount = Decimal("0")
    unit = block.get("Unit", "USD")
    return amount, unit
