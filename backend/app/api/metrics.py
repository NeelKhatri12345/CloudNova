"""
CloudWatch metrics API — EC2, RDS, Aurora, Lambda, and EBS.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.ebs_metrics import EBSMetricsResponse
from app.schemas.ec2_metrics import EC2MetricsResponse
from app.schemas.lambda_metrics import LambdaMetricsResponse
from app.schemas.rds_metrics import RDSMetricsResponse
from app.services.ebs_metrics_service import EBSMetricsService
from app.services.ec2_metrics_service import EC2MetricsService
from app.services.lambda_metrics_service import LambdaMetricsService
from app.services.rds_metrics_service import RDSMetricsService

router = APIRouter(
    prefix="/metrics",
    tags=["Metrics"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_ec2_metrics_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EC2MetricsService:
    return EC2MetricsService(session)


async def _get_rds_metrics_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RDSMetricsService:
    return RDSMetricsService(session)


async def _get_lambda_metrics_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LambdaMetricsService:
    return LambdaMetricsService(session)


async def _get_ebs_metrics_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EBSMetricsService:
    return EBSMetricsService(session)


def _default_start() -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=7)


def _default_end() -> datetime:
    return datetime.now(timezone.utc)


async def _metrics_time_range(
    start_time: Annotated[
        Optional[datetime],
        Query(description="Inclusive UTC start time (ISO-8601). Defaults to 7 days ago."),
    ] = None,
    end_time: Annotated[
        Optional[datetime],
        Query(description="Exclusive UTC end time (ISO-8601). Defaults to now."),
    ] = None,
) -> Tuple[datetime, datetime]:
    start = start_time or _default_start()
    end = end_time or _default_end()

    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    else:
        start = start.astimezone(timezone.utc)

    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    else:
        end = end.astimezone(timezone.utc)

    if start >= end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"start_time ({start.isoformat()}) must be strictly before "
                f"end_time ({end.isoformat()})."
            ),
        )
    return start, end


MetricsTimeRangeDep = Annotated[Tuple[datetime, datetime], Depends(_metrics_time_range)]


@router.get(
    "/ec2/{resource_id}",
    response_model=EC2MetricsResponse,
    status_code=status.HTTP_200_OK,
    summary="EC2 instance CloudWatch metrics",
    description=(
        "Fetch CloudWatch metrics for a discovered EC2 instance using the "
        "instance's inventory region and the connected account AssumeRole "
        "credentials.\n\n"
        "Supported metrics: CPUUtilization, NetworkIn, NetworkOut, "
        "DiskReadOps, DiskWriteOps.\n\n"
        "Metrics with no datapoints are reported in ``metrics_without_data`` "
        "and are **not** zero-filled."
    ),
)
async def get_ec2_instance_metrics(
    current_user: ActiveUserDep,
    service: Annotated[EC2MetricsService, Depends(_get_ec2_metrics_service)],
    resource_id: Annotated[str, Path(description="EC2 instance ID (e.g. i-0abc123).")],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    time_range: MetricsTimeRangeDep,
    metric_names: Annotated[
        Optional[List[str]],
        Query(description="Subset of supported metrics. Defaults to all five."),
    ] = None,
) -> EC2MetricsResponse:
    start, end = time_range
    return await service.get_instance_metrics(
        user_id=current_user.id,
        account_id=account_id,
        resource_id=resource_id,
        start_time=start,
        end_time=end,
        metric_names=metric_names,
    )


@router.get(
    "/rds/instance/{resource_id}",
    response_model=RDSMetricsResponse,
    status_code=status.HTTP_200_OK,
    summary="RDS DB instance CloudWatch metrics",
    description=(
        "Fetch CloudWatch metrics for a discovered RDS DB instance "
        "(``DBInstanceIdentifier`` dimension) in the resource's inventory region.\n\n"
        "Supported metrics: CPUUtilization, DatabaseConnections, FreeableMemory, "
        "ReadIOPS, WriteIOPS."
    ),
)
async def get_rds_db_instance_metrics(
    current_user: ActiveUserDep,
    service: Annotated[RDSMetricsService, Depends(_get_rds_metrics_service)],
    resource_id: Annotated[str, Path(description="RDS DB instance identifier.")],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    time_range: MetricsTimeRangeDep,
    metric_names: Annotated[
        Optional[List[str]],
        Query(description="Subset of supported RDS metrics. Defaults to all five."),
    ] = None,
) -> RDSMetricsResponse:
    start, end = time_range
    return await service.get_db_instance_metrics(
        user_id=current_user.id,
        account_id=account_id,
        resource_id=resource_id,
        start_time=start,
        end_time=end,
        metric_names=metric_names,
    )


@router.get(
    "/rds/cluster/{resource_id}",
    response_model=RDSMetricsResponse,
    status_code=status.HTTP_200_OK,
    summary="Aurora / RDS cluster CloudWatch metrics",
    description=(
        "Fetch CloudWatch metrics for a discovered Aurora or RDS cluster "
        "(``DBClusterIdentifier`` dimension) in the resource's inventory region.\n\n"
        "Supported metrics: CPUUtilization, DatabaseConnections, FreeableMemory, "
        "ReadIOPS, WriteIOPS."
    ),
)
async def get_rds_cluster_metrics(
    current_user: ActiveUserDep,
    service: Annotated[RDSMetricsService, Depends(_get_rds_metrics_service)],
    resource_id: Annotated[str, Path(description="RDS/Aurora cluster identifier.")],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    time_range: MetricsTimeRangeDep,
    metric_names: Annotated[
        Optional[List[str]],
        Query(description="Subset of supported RDS metrics. Defaults to all five."),
    ] = None,
) -> RDSMetricsResponse:
    start, end = time_range
    return await service.get_cluster_metrics(
        user_id=current_user.id,
        account_id=account_id,
        resource_id=resource_id,
        start_time=start,
        end_time=end,
        metric_names=metric_names,
    )


@router.get(
    "/lambda/{resource_id}",
    response_model=LambdaMetricsResponse,
    status_code=status.HTTP_200_OK,
    summary="Lambda function CloudWatch metrics",
    description=(
        "Fetch CloudWatch metrics for a discovered Lambda function "
        "(``FunctionName`` dimension) in the resource's inventory region.\n\n"
        "Supported metrics: Invocations, Errors, Duration, Throttles, "
        "ConcurrentExecutions."
    ),
)
async def get_lambda_function_metrics(
    current_user: ActiveUserDep,
    service: Annotated[LambdaMetricsService, Depends(_get_lambda_metrics_service)],
    resource_id: Annotated[str, Path(description="Lambda function name.")],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    time_range: MetricsTimeRangeDep,
    metric_names: Annotated[
        Optional[List[str]],
        Query(description="Subset of supported Lambda metrics. Defaults to all five."),
    ] = None,
) -> LambdaMetricsResponse:
    start, end = time_range
    return await service.get_function_metrics(
        user_id=current_user.id,
        account_id=account_id,
        resource_id=resource_id,
        start_time=start,
        end_time=end,
        metric_names=metric_names,
    )


@router.get(
    "/ebs/{resource_id}",
    response_model=EBSMetricsResponse,
    status_code=status.HTTP_200_OK,
    summary="EBS volume CloudWatch metrics",
    description=(
        "Fetch CloudWatch metrics for a discovered EBS volume "
        "(``VolumeId`` dimension) in the resource's inventory region.\n\n"
        "Supported metrics: VolumeReadOps, VolumeWriteOps, VolumeReadBytes, "
        "VolumeWriteBytes."
    ),
)
async def get_ebs_volume_metrics(
    current_user: ActiveUserDep,
    service: Annotated[EBSMetricsService, Depends(_get_ebs_metrics_service)],
    resource_id: Annotated[str, Path(description="EBS volume ID (e.g. vol-0abc123).")],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    time_range: MetricsTimeRangeDep,
    metric_names: Annotated[
        Optional[List[str]],
        Query(description="Subset of supported EBS metrics. Defaults to all four."),
    ] = None,
) -> EBSMetricsResponse:
    start, end = time_range
    return await service.get_volume_metrics(
        user_id=current_user.id,
        account_id=account_id,
        resource_id=resource_id,
        start_time=start,
        end_time=end,
        metric_names=metric_names,
    )
