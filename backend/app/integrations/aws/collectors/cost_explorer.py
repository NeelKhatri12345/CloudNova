"""
CostExplorerCollector
=====================
Collects **daily** AWS costs grouped by SERVICE × REGION for one AWS account.

Design notes
------------
* Inherits nothing from ``BaseCollector`` — cost data is fundamentally
  different from inventory resources (no region scan, no tags, no state).
* Delegates all boto3 I/O (pagination, throttle retry) to
  ``CostExplorerIntegration``, which already handles ``NextPageToken`` loops
  and exponential back-off.
* Raises ``AWSIntegrationError`` sub-classes on API failures so callers can
  handle them in a typed way without inspecting exception messages.
* Returns ``DailyServiceRegionCostReport`` — an immutable Pydantic value
  object containing a flat list of ``DailyServiceRegionCostRecord`` DTOs plus
  a grand total.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import List, Optional

from app.core.logging import get_logger
from app.integrations.aws.client_factory import AWSClientFactory
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import AWSConfigurationError, AWSIntegrationError
from app.integrations.aws.services.cost_explorer import CostExplorerIntegration
from app.schemas.cost_explorer import (
    CostAmount,
    CostMetric,
    DailyServiceRegionCostRecord,
    DailyServiceRegionCostReport,
)

logger = get_logger(__name__)

# Cost Explorer is a global service available only in us-east-1.
_CE_REGION = "us-east-1"

# GroupBy dimensions used for the SERVICE × REGION query.
_GROUP_BY = [
    {"Type": "DIMENSION", "Key": "SERVICE"},
    {"Type": "DIMENSION", "Key": "REGION"},
]


class CostExplorerCollector:
    """Collects daily costs grouped by SERVICE and REGION from AWS Cost Explorer.

    Usage::

        from app.integrations.aws import AWSClientFactory, AWSAssumeRoleConfig
        from app.integrations.aws.collectors.cost_explorer import CostExplorerCollector

        collector = CostExplorerCollector(
            client_factory,
            assume_role_config=AWSAssumeRoleConfig(
                role_arn="arn:aws:iam::123456789012:role/CloudNovaReader"
            ),
        )
        report = collector.collect(
            aws_account_id="123456789012",
            start_date=date(2026, 7, 1),
            end_date=date(2026, 7, 31),   # exclusive — CE convention
        )
        for rec in report.records:
            print(rec.date, rec.service, rec.region, rec.amount, rec.currency)
    """

    def __init__(
        self,
        client_factory: AWSClientFactory,
        *,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
        session_config: Optional[AWSSessionConfig] = None,
    ) -> None:
        """
        Args:
            client_factory:    Shared ``AWSClientFactory`` (owns the session manager).
            assume_role_config: Role to assume when calling the CE API.  Required
                                unless the application already runs with CE permissions
                                via its instance profile.
            session_config:    Optional session overrides.  The region is always
                                forced to ``us-east-1`` regardless of what is set here.
        """
        if assume_role_config is None:
            logger.debug(
                "CostExplorerCollector created without AssumeRole config; "
                "CE calls will use the default credential chain."
            )

        self._client_factory = client_factory
        self._assume_role_config = assume_role_config

        # Cost Explorer only works in us-east-1 — override whatever region was given.
        base_cfg = session_config or AWSSessionConfig()
        self._session_config = base_cfg.model_copy(
            update={"region_name": _CE_REGION}
        )

        # Lazy-initialised integration so we don't pay for role assumption
        # until the first collect() call.
        self._integration: Optional[CostExplorerIntegration] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def collect(
        self,
        aws_account_id: str,
        start_date: date,
        end_date: date,
        *,
        metric: CostMetric = CostMetric.UNBLENDED_COST,
    ) -> DailyServiceRegionCostReport:
        """Fetch daily costs grouped by SERVICE × REGION.

        Args:
            aws_account_id: 12-digit AWS account ID used only for report
                            attribution — it is NOT used to derive which
                            account to query (the role ARN determines that).
            start_date:     Inclusive start date.
            end_date:       Exclusive end date (Cost Explorer convention).
                            ``end_date`` must be strictly after ``start_date``.
            metric:         Cost metric to retrieve.  Defaults to
                            ``UnblendedCost``.

        Returns:
            ``DailyServiceRegionCostReport`` containing one
            ``DailyServiceRegionCostRecord`` per (day, service, region) triple,
            plus a grand total.

        Raises:
            ValueError:               If ``start_date >= end_date`` or either
                                      date is None.
            AWSConfigurationError:    If the date range exceeds CE limits.
            AWSIntegrationError:      On any CE API error after retries are
                                      exhausted.
        """
        self._validate_dates(start_date, end_date)

        logger.info(
            "[%s] CostExplorerCollector.collect start=%s end=%s metric=%s",
            aws_account_id,
            start_date,
            end_date,
            metric.value,
        )

        integration = self._get_integration()

        try:
            raw_pages = integration.get_cost_and_usage(
                start=start_date.strftime("%Y-%m-%d"),
                end=end_date.strftime("%Y-%m-%d"),
                granularity="DAILY",
                metrics=[metric.value],
                group_by=_GROUP_BY,
            )
        except AWSIntegrationError:
            # Already structured — re-raise as-is.
            raise
        except Exception as exc:
            # Wrap unexpected errors so callers always see AWSIntegrationError.
            raise AWSIntegrationError(
                f"Unexpected error during Cost Explorer query: {exc}",
                service="ce",
                operation="get_cost_and_usage",
            ) from exc

        records, total_amount, currency = self._parse_results(
            raw_pages, aws_account_id, metric,
        )

        logger.info(
            "[%s] Collected %d cost records, total=%s %s",
            aws_account_id,
            len(records),
            total_amount,
            currency,
        )

        return DailyServiceRegionCostReport(
            aws_account_id=aws_account_id,
            start_date=start_date,
            end_date=end_date,
            metric=metric.value,
            records=records,
            total=CostAmount(amount=total_amount, unit=currency),
            currency=currency,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_integration(self) -> CostExplorerIntegration:
        """Return the cached ``CostExplorerIntegration``, creating it on first use."""
        if self._integration is None:
            self._integration = CostExplorerIntegration(
                self._client_factory,
                assume_role_config=self._assume_role_config,
                session_config=self._session_config,
            )
        return self._integration

    @staticmethod
    def _validate_dates(start_date: date, end_date: date) -> None:
        """Raise ``ValueError`` for invalid date ranges."""
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date must not be None.")
        if start_date >= end_date:
            raise ValueError(
                f"start_date ({start_date}) must be strictly before "
                f"end_date ({end_date})."
            )
        # CE DAILY data goes back at most 14 months.
        from datetime import datetime, timezone
        from datetime import timedelta as td
        fourteen_months_ago = datetime.now(timezone.utc).date() - td(days=427)
        if start_date < fourteen_months_ago:
            raise AWSConfigurationError(
                f"start_date ({start_date}) is older than the 14-month CE "
                "data retention window.",
                service="ce",
                operation="get_cost_and_usage",
            )

    @staticmethod
    def _parse_results(
        raw_pages: list,
        aws_account_id: str,
        metric: CostMetric,
    ) -> tuple[list[DailyServiceRegionCostRecord], Decimal, str]:
        """Convert raw CE ``ResultsByTime`` entries into DTOs.

        Returns:
            (records, total_amount, currency)
        """
        records: List[DailyServiceRegionCostRecord] = []
        running_total = Decimal("0")
        currency = "USD"

        for entry in raw_pages:
            period_start = entry.get("TimePeriod", {}).get("Start", "")
            estimated = entry.get("Estimated", False)

            try:
                record_date = date.fromisoformat(period_start)
            except (ValueError, TypeError):
                logger.warning(
                    "CostExplorerCollector: could not parse period start '%s' — skipping",
                    period_start,
                )
                continue

            for group in entry.get("Groups", []):
                keys = group.get("Keys", [])
                # CE returns keys in the same order as GroupBy → [SERVICE, REGION]
                service = keys[0] if len(keys) > 0 else "Unknown"
                region = keys[1] if len(keys) > 1 else ""

                metrics_block = group.get("Metrics", {}).get(metric.value, {})
                amount, unit = _parse_amount_unit(metrics_block)
                currency = unit
                running_total += amount

                records.append(
                    DailyServiceRegionCostRecord(
                        aws_account_id=aws_account_id,
                        usage_date=record_date,
                        service=service,
                        region=region,
                        amount=amount,
                        currency=unit,
                        metric=metric.value,
                        estimated=estimated,
                    )
                )

        return records, running_total, currency


# ---------------------------------------------------------------------------
# Shared parsing utility (mirrors the one in cost_explorer_service.py
# to avoid importing from the service layer into the integration layer)
# ---------------------------------------------------------------------------

def _parse_amount_unit(block: dict) -> tuple[Decimal, str]:
    """Parse ``{"Amount": "1.23", "Unit": "USD"}`` → ``(Decimal, str)``."""
    try:
        amount = Decimal(block.get("Amount", "0"))
    except InvalidOperation:
        amount = Decimal("0")
    unit = block.get("Unit", "USD")
    return amount, unit
