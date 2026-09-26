"""
ResourceIntelligenceService — unified inventory, cost, and metrics input.

Combines existing services without modifying their behavior:
* Inventory (``CloudResourceRepository``)
* Cost correlation (``CostCorrelationService``)
* CloudWatch metrics (EC2 / EBS / RDS / Lambda metric services)
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.inventory_repository import CloudResourceRepository
from app.schemas.cost_correlation import CostAttributionLevel
from app.schemas.inventory import ResourceType
from app.schemas.resource_intelligence import (
    DataSourceStatus,
    IntelligenceMetricPoint,
    ResourceCostIntelligence,
    ResourceIntelligenceRecord,
    ResourceIntelligenceResponse,
    ResourceMetricsIntelligence,
)
from app.services.cloudwatch_metrics_support import (
    CloudWatchMetricsFetcher,
    build_shared_fetcher,
    resolve_metrics_account,
)
from app.services.cost_correlation_service import CostCorrelationService
from app.services.ebs_metrics_service import EBSMetricsService
from app.services.ec2_metrics_service import EC2MetricsService
from app.services.lambda_metrics_service import LambdaMetricsService
from app.services.rds_metrics_service import RDSMetricsService
from app.services.dynamodb_metrics_service import DynamoDBMetricsService

logger = get_logger(__name__)

_SUPPORTED_TYPES = frozenset(
    {
        ResourceType.EC2_INSTANCE.value,
        ResourceType.EBS_VOLUME.value,
        ResourceType.RDS_INSTANCE.value,
        ResourceType.RDS_CLUSTER.value,
        ResourceType.LAMBDA_FUNCTION.value,
        ResourceType.DYNAMODB_TABLE.value,
    }
)


class ResourceIntelligenceService:
    """Build normalized resource intelligence records for optimization."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.inventory_repo = CloudResourceRepository(session)
        self.cost_correlation = CostCorrelationService(session)
        self.ec2_metrics = EC2MetricsService(session)
        self.ebs_metrics = EBSMetricsService(session)
        self.rds_metrics = RDSMetricsService(session)
        self.lambda_metrics = LambdaMetricsService(session)
        self.dynamodb_metrics = DynamoDBMetricsService(session)

    async def get_resources(
        self,
        user_id: int,
        account_id: int,
        *,
        cost_start_date: date,
        cost_end_date: date,
        metrics_start_time: datetime,
        metrics_end_time: datetime,
        resource_type: Optional[str] = None,
        service: Optional[str] = None,
        region: Optional[str] = None,
    ) -> ResourceIntelligenceResponse:
        """Return intelligence records for supported resources in one account."""
        account = await resolve_metrics_account(
            self.accounts_repo,
            user_id,
            account_id,
        )

        if resource_type is not None and resource_type not in _SUPPORTED_TYPES:
            return ResourceIntelligenceResponse(
                account_id=account.id,
                aws_account_id=account.aws_account_id,
                cost_start_date=cost_start_date,
                cost_end_date=cost_end_date,
                metrics_start_time=metrics_start_time,
                metrics_end_time=metrics_end_time,
                resources=[],
                total=0,
            )

        inventory = await self.inventory_repo.list_by_account(
            account.id,
            resource_type=resource_type,
            service=service,
            region=region,
        )

        candidates = [
            r
            for r in inventory
            if r.resource_type in _SUPPORTED_TYPES
            and not (r.resource_metadata or {}).get("is_default")
            and not (r.resource_metadata or {}).get("is_aws_managed")
        ]

        cost_map, cost_source_error = await self._load_cost_map(
            user_id,
            account_id,
            cost_start_date,
            cost_end_date,
        )

        shared_fetcher: Optional[CloudWatchMetricsFetcher] = None
        if candidates and getattr(account, "role_arn", None) and isinstance(account.role_arn, str):
            try:
                shared_fetcher = build_shared_fetcher(
                    account,
                    region="us-east-1",
                    session_prefix="CloudNova-IntelligenceMetrics",
                )
            except Exception as exc:
                logger.warning(
                    "[resource-intelligence] could not build shared fetcher: %s",
                    exc,
                )

        metrics_results = await asyncio.gather(
            *[
                self._fetch_metrics(
                    user_id,
                    account_id,
                    resource,
                    metrics_start_time,
                    metrics_end_time,
                    account=account,
                    shared_fetcher=shared_fetcher,
                )
                for resource in candidates
            ],
            return_exceptions=True,
        )

        records: List[ResourceIntelligenceRecord] = []
        for resource, metrics_intel in zip(candidates, metrics_results):
            if isinstance(metrics_intel, Exception):
                logger.error(
                    "[resource-intelligence] unexpected error fetching metrics for resource=%s: %s",
                    resource.resource_id,
                    metrics_intel,
                )
                metrics_intel = ResourceMetricsIntelligence(
                    status=DataSourceStatus.UNAVAILABLE,
                    error=str(metrics_intel),
                )
            cost_intel = self._build_cost_intelligence(
                resource,
                cost_map,
                cost_source_error,
            )
            records.append(
                ResourceIntelligenceRecord(
                    account_id=account.id,
                    aws_account_id=account.aws_account_id,
                    resource_id=resource.resource_id,
                    resource_type=resource.resource_type,
                    service=resource.service,
                    region=resource.region,
                    status=resource.status,
                    metadata=dict(resource.resource_metadata or {}),
                    cost=cost_intel.cost,
                    currency=cost_intel.currency,
                    cost_attribution=cost_intel.attribution,
                    cost_detail=cost_intel,
                    metrics=metrics_intel,
                )
            )

        records.sort(key=lambda r: (r.resource_type, r.resource_id))

        logger.info(
            "[resource-intelligence] account=%s resources=%d cost_error=%s",
            account.aws_account_id,
            len(records),
            bool(cost_source_error),
        )

        return ResourceIntelligenceResponse(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            cost_start_date=cost_start_date,
            cost_end_date=cost_end_date,
            metrics_start_time=metrics_start_time,
            metrics_end_time=metrics_end_time,
            resources=records,
            total=len(records),
        )

    async def _load_cost_map(
        self,
        user_id: int,
        account_id: int,
        start_date: date,
        end_date: date,
    ) -> Tuple[Dict[Tuple[str, str], object], Optional[str]]:
        try:
            response = await self.cost_correlation.get_correlation(
                user_id,
                account_id,
                start_date,
                end_date,
            )
        except HTTPException as exc:
            return {}, exc.detail
        except Exception as exc:
            logger.error("[resource-intelligence] cost correlation failed: %s", exc)
            return {}, str(exc)

        cost_map = {(item.resource_id, item.resource_type): item for item in response.resources}
        return cost_map, None

    def _build_cost_intelligence(
        self,
        resource,
        cost_map: Dict[Tuple[str, str], object],
        cost_source_error: Optional[str],
    ) -> ResourceCostIntelligence:
        if cost_source_error:
            return ResourceCostIntelligence(
                status=DataSourceStatus.UNAVAILABLE,
                error=cost_source_error,
            )

        key = (resource.resource_id, resource.resource_type)
        correlated = cost_map.get(key)
        if correlated is None:
            return ResourceCostIntelligence(
                status=DataSourceStatus.AVAILABLE,
                cost=None,
                currency=None,
                attribution=CostAttributionLevel.NONE,
            )

        return ResourceCostIntelligence(
            status=DataSourceStatus.AVAILABLE,
            cost=correlated.cost,
            currency=correlated.currency,
            attribution=correlated.attribution,
            pool_service=correlated.pool_service,
            pool_region=correlated.pool_region,
            pool_total=correlated.pool_total,
            resources_in_pool=correlated.resources_in_pool,
        )

    async def _fetch_metrics(
        self,
        user_id: int,
        account_id: int,
        resource,
        start_time: datetime,
        end_time: datetime,
        *,
        account: Optional[Any] = None,
        shared_fetcher: Optional[CloudWatchMetricsFetcher] = None,
    ) -> ResourceMetricsIntelligence:
        fetcher = self._metrics_fetcher(resource.resource_type)
        if fetcher is None:
            return ResourceMetricsIntelligence(status=DataSourceStatus.UNSUPPORTED)

        try:
            response = await fetcher(
                user_id,
                account_id,
                resource.resource_id,
                start_time,
                end_time,
                account=account,
                resource=resource,
                shared_fetcher=shared_fetcher,
            )
        except HTTPException as exc:
            return ResourceMetricsIntelligence(
                status=DataSourceStatus.UNAVAILABLE,
                error=str(exc.detail),
            )
        except Exception as exc:
            logger.warning(
                "[resource-intelligence] metrics failed resource=%s type=%s: %s",
                resource.resource_id,
                resource.resource_type,
                exc,
            )
            return ResourceMetricsIntelligence(
                status=DataSourceStatus.UNAVAILABLE,
                error=str(exc),
            )

        records = [
            IntelligenceMetricPoint(
                metric_name=point.metric_name,
                timestamp=point.timestamp,
                value=point.value,
                unit=point.unit,
                statistic=point.statistic,
            )
            for point in response.records
        ]

        return ResourceMetricsIntelligence(
            status=DataSourceStatus.AVAILABLE,
            records=records,
            metrics_with_data=list(response.metrics_with_data),
            metrics_without_data=list(response.metrics_without_data),
        )

    def _metrics_fetcher(
        self,
        resource_type: str,
    ) -> Optional[Callable]:
        if resource_type == ResourceType.EC2_INSTANCE.value:
            return self.ec2_metrics.get_instance_metrics
        if resource_type == ResourceType.EBS_VOLUME.value:
            return self.ebs_metrics.get_volume_metrics
        if resource_type == ResourceType.RDS_INSTANCE.value:
            return self.rds_metrics.get_db_instance_metrics
        if resource_type == ResourceType.RDS_CLUSTER.value:
            return self.rds_metrics.get_cluster_metrics
        if resource_type == ResourceType.LAMBDA_FUNCTION.value:
            return self.lambda_metrics.get_function_metrics
        if resource_type == ResourceType.DYNAMODB_TABLE.value:
            return self.dynamodb_metrics.get_table_metrics
        return None
