"""
RDS / Aurora CloudWatch metrics — async API service.

Uses shared CloudWatch helpers from :mod:`cloudwatch_metrics_support`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.integrations.aws.services.cloudwatch import RDS_METRIC_DEFINITIONS
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.inventory_repository import CloudResourceRepository
from app.schemas.inventory import ResourceType
from app.schemas.rds_metrics import RDSMetricRecord, RDSMetricsResponse
from app.services.cloudwatch_metrics_support import (
    build_metric_records,
    resolve_metrics_account,
    run_cloudwatch_fetch,
    validate_metric_names,
)

logger = get_logger(__name__)

_RDS_INSTANCE_TYPE = ResourceType.RDS_INSTANCE.value
_RDS_CLUSTER_TYPE = ResourceType.RDS_CLUSTER.value


class RDSMetricsService:
    """Authenticated API service for RDS and Aurora CloudWatch metrics."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.inventory_repo = CloudResourceRepository(session)

    async def get_db_instance_metrics(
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
    ) -> RDSMetricsResponse:
        """Fetch CloudWatch metrics for one discovered RDS DB instance."""
        return await self._get_metrics(
            user_id=user_id,
            account_id=account_id,
            resource_id=resource_id,
            resource_type=_RDS_INSTANCE_TYPE,
            not_found_detail="RDS DB instance not found in inventory for this account.",
            start_time=start_time,
            end_time=end_time,
            metric_names=metric_names,
            account=account,
            resource=resource,
            shared_fetcher=shared_fetcher,
            session_manager=session_manager,
            fetch=lambda fetcher, res, requested: fetcher.integration.get_rds_db_instance_metrics(
                db_instance_identifier=res.resource_id,
                region_name=res.region,
                start_time=start_time,
                end_time=end_time,
                metric_names=requested,
            ),
            log_label="rds-instance-metrics",
            session_prefix="CloudNova-RDSMetrics",
        )

    async def get_cluster_metrics(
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
    ) -> RDSMetricsResponse:
        """Fetch CloudWatch metrics for one discovered Aurora/RDS cluster."""
        return await self._get_metrics(
            user_id=user_id,
            account_id=account_id,
            resource_id=resource_id,
            resource_type=_RDS_CLUSTER_TYPE,
            not_found_detail="RDS/Aurora cluster not found in inventory for this account.",
            start_time=start_time,
            end_time=end_time,
            metric_names=metric_names,
            account=account,
            resource=resource,
            shared_fetcher=shared_fetcher,
            session_manager=session_manager,
            fetch=lambda fetcher, res, requested: fetcher.integration.get_rds_db_cluster_metrics(
                db_cluster_identifier=res.resource_id,
                region_name=res.region,
                start_time=start_time,
                end_time=end_time,
                metric_names=requested,
            ),
            log_label="rds-cluster-metrics",
            session_prefix="CloudNova-AuroraMetrics",
        )

    async def _get_metrics(
        self,
        *,
        user_id: int,
        account_id: int,
        resource_id: str,
        resource_type: str,
        not_found_detail: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]],
        fetch,
        log_label: str,
        session_prefix: str,
        account: Optional[Any] = None,
        resource: Optional[Any] = None,
        shared_fetcher: Optional[Any] = None,
        session_manager: Optional[Any] = None,
    ) -> RDSMetricsResponse:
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
                resource_type,
            )
            if resource is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=not_found_detail,
                )

        requested = metric_names or list(RDS_METRIC_DEFINITIONS.keys())
        validate_metric_names(requested, RDS_METRIC_DEFINITIONS, label="RDS")

        raw_metrics = await run_cloudwatch_fetch(
            account,
            resource.region,
            session_prefix,
            log_label,
            lambda fetcher: fetch(fetcher, resource, requested),
            shared_fetcher=shared_fetcher,
            session_manager=session_manager,
        )

        records, with_data, without_data = build_metric_records(
            raw_metrics,
            account_id=account.id,
            resource_id=resource.resource_id,
            region=resource.region,
            record_class=RDSMetricRecord,
            extra_fields={"resource_type": resource_type},
        )

        logger.info(
            "[%s] account=%s resource=%s type=%s region=%s records=%d with_data=%s without_data=%s",
            log_label,
            account.aws_account_id,
            resource.resource_id,
            resource_type,
            resource.region,
            len(records),
            with_data,
            without_data,
        )

        return RDSMetricsResponse(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            resource_id=resource.resource_id,
            resource_type=resource_type,
            region=resource.region,
            start_time=start_time,
            end_time=end_time,
            records=records,
            metrics_requested=requested,
            metrics_with_data=with_data,
            metrics_without_data=without_data,
        )
