"""
Lambda CloudWatch metrics — async API service.

Uses shared CloudWatch helpers from :mod:`cloudwatch_metrics_support`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.integrations.aws.services.cloudwatch import LAMBDA_METRIC_DEFINITIONS
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.inventory_repository import CloudResourceRepository
from app.schemas.inventory import ResourceType
from app.schemas.lambda_metrics import LambdaMetricRecord, LambdaMetricsResponse
from app.services.cloudwatch_metrics_support import (
    build_metric_records,
    resolve_metrics_account,
    run_cloudwatch_fetch,
    validate_metric_names,
)

logger = get_logger(__name__)

_LAMBDA_RESOURCE_TYPE = ResourceType.LAMBDA_FUNCTION.value


class LambdaMetricsService:
    """Authenticated API service for Lambda CloudWatch metrics."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.inventory_repo = CloudResourceRepository(session)

    async def get_function_metrics(
        self,
        user_id: int,
        account_id: int,
        resource_id: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        *,
        account: Optional[Any] = None,
        resource: Optional[Any] = None,
        shared_fetcher: Optional[Any] = None,
        session_manager: Optional[Any] = None,
    ) -> LambdaMetricsResponse:
        """Fetch CloudWatch metrics for one discovered Lambda function."""
        if account is None:
            account = await resolve_metrics_account(
                self.accounts_repo,
                user_id,
                account_id,
            )
        if resource is None:
            resource = await self.inventory_repo.get_by_resource_id(
                account.id,
                resource_id,
                _LAMBDA_RESOURCE_TYPE,
            )
            if resource is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Lambda function not found in inventory for this account.",
                )

        requested = metric_names or list(LAMBDA_METRIC_DEFINITIONS.keys())
        validate_metric_names(requested, LAMBDA_METRIC_DEFINITIONS, label="Lambda")

        raw_metrics = await run_cloudwatch_fetch(
            account,
            resource.region,
            "CloudNova-LambdaMetrics",
            "lambda-metrics",
            lambda fetcher: fetcher.integration.get_lambda_function_metrics(
                function_name=resource.resource_id,
                region_name=resource.region,
                start_time=start_time,
                end_time=end_time,
                metric_names=requested,
            ),
            shared_fetcher=shared_fetcher,
            session_manager=session_manager,
        )

        records, with_data, without_data = build_metric_records(
            raw_metrics,
            account_id=account.id,
            resource_id=resource.resource_id,
            region=resource.region,
            record_class=LambdaMetricRecord,
            extra_fields={"resource_type": _LAMBDA_RESOURCE_TYPE},
        )

        logger.info(
            "[lambda-metrics] account=%s function=%s region=%s records=%d "
            "with_data=%s without_data=%s",
            account.aws_account_id,
            resource.resource_id,
            resource.region,
            len(records),
            with_data,
            without_data,
        )

        return LambdaMetricsResponse(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            resource_id=resource.resource_id,
            resource_type=_LAMBDA_RESOURCE_TYPE,
            region=resource.region,
            start_time=start_time,
            end_time=end_time,
            records=records,
            metrics_requested=requested,
            metrics_with_data=with_data,
            metrics_without_data=without_data,
        )
