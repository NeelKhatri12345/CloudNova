"""
Shared helpers for CloudWatch metrics API services (EC2, RDS, Aurora).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple, Type, TypeVar

from fastapi import HTTPException, status

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.integrations.aws import AWSClientFactory, AWSSessionManager
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import AWSIntegrationError
from app.integrations.aws.services.cloudwatch import (
    CloudWatchIntegration,
    calculate_optimal_period,
)

# Re-exported so callers can import from one place.
__all__ = [
    "CloudWatchMetricsFetcher",
    "build_shared_fetcher",
    "calculate_optimal_period",
    "resolve_metrics_account",
    "validate_metric_names",
    "run_cloudwatch_fetch",
    "build_metric_records",
]

logger = get_logger(__name__)

RecordT = TypeVar("RecordT")
ResponseT = TypeVar("ResponseT")


class CloudWatchMetricsFetcher:
    """Blocking CloudWatch fetcher for one assumed role + region."""

    def __init__(
        self,
        *,
        role_arn: str,
        region_name: str,
        role_session_name: str,
        client_factory: Optional[AWSClientFactory] = None,
        session_manager: Optional[AWSSessionManager] = None,
    ) -> None:
        _sm = session_manager or AWSSessionManager()
        self._client_factory = client_factory or AWSClientFactory(_sm)
        self._integration = CloudWatchIntegration(
            self._client_factory,
            assume_role_config=AWSAssumeRoleConfig(
                role_arn=role_arn,
                role_session_name=role_session_name,
            ),
            session_config=AWSSessionConfig(region_name=region_name),
        )

    @property
    def integration(self) -> CloudWatchIntegration:
        return self._integration


async def resolve_metrics_account(accounts_repo, user_id: int, account_id: int):
    account = await accounts_repo.get_by_id_for_user(account_id, user_id)
    if account is None or not account.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AWS account not found or inactive.",
        )
    return account


def validate_metric_names(
    requested: List[str],
    allowed: dict,
    *,
    label: str,
) -> None:
    invalid = [name for name in requested if name not in allowed]
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported {label} metric name(s): {', '.join(invalid)}",
        )


def build_shared_fetcher(
    account,
    region: str = "us-east-1",
    session_prefix: str = "CloudNova-CloudWatchMetrics",
    session_manager: Optional[AWSSessionManager] = None,
) -> CloudWatchMetricsFetcher:
    """Build a *single* ``CloudWatchMetricsFetcher`` whose ``AWSSessionManager``
    can be reused across many ``run_cloudwatch_fetch`` calls for the same account.
    Pass the result as the ``shared_fetcher`` kwarg to avoid one STS ``AssumeRole``
    per resource.
    """
    return CloudWatchMetricsFetcher(
        role_arn=account.role_arn,
        region_name=region,
        role_session_name=f"{session_prefix}-{account.aws_account_id}",
        session_manager=session_manager,
    )


async def run_cloudwatch_fetch(
    account,
    region: str,
    session_prefix: str,
    log_prefix: str,
    fn: Callable[[CloudWatchMetricsFetcher], list],
    *,
    shared_fetcher: Optional[CloudWatchMetricsFetcher] = None,
    session_manager: Optional[AWSSessionManager] = None,
) -> list:
    """Run ``fn`` against a CloudWatch fetcher, reusing ``shared_fetcher`` or
    ``session_manager`` when provided to avoid redundant STS ``AssumeRole`` calls.
    """
    def _call() -> list:
        fetcher = shared_fetcher or CloudWatchMetricsFetcher(
            role_arn=account.role_arn,
            region_name=region,
            role_session_name=f"{session_prefix}-{account.aws_account_id}",
            session_manager=session_manager,
        )
        return fn(fetcher)

    try:
        return await run_blocking(_call)
    except AWSIntegrationError as exc:
        logger.error(
            "[%s] CloudWatch error account=%s region=%s: %s",
            log_prefix,
            account.aws_account_id,
            region,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"CloudWatch API error: {exc}",
        ) from exc


def build_metric_records(
    raw_metrics: list,
    *,
    account_id: int,
    resource_id: str,
    region: str,
    record_class: Type[RecordT],
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[List[RecordT], List[str], List[str]]:
    records: List[RecordT] = []
    with_data: List[str] = []
    without_data: List[str] = []

    for metric in raw_metrics:
        metric_name = metric["metric_name"]
        statistic = metric["statistic"]
        unit = metric["unit"]
        datapoints = metric["datapoints"]

        if datapoints:
            with_data.append(metric_name)
        else:
            without_data.append(metric_name)

        for dp in datapoints:
            ts = dp["Timestamp"]
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            else:
                ts = ts.astimezone(timezone.utc)

            value = CloudWatchIntegration.parse_datapoint_value(dp, statistic)
            payload = {
                "account_id": account_id,
                "resource_id": resource_id,
                "region": region,
                "metric_name": metric_name,
                "timestamp": ts,
                "value": value,
                "unit": unit,
                "statistic": statistic,
            }
            if extra_fields:
                payload.update(extra_fields)
            records.append(record_class(**payload))

    records.sort(key=lambda r: (r.metric_name, r.timestamp))
    return records, with_data, without_data
