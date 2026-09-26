"""
Low-level AWS CloudWatch integration for EC2, RDS/Aurora, Lambda, and EBS metrics.

Uses ``GetMetricStatistics`` against each resource's regional CloudWatch endpoint.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import math
from typing import Any, Dict, List, Optional, Tuple

from app.integrations.aws.services.base import BaseAWSService

_EC2_NAMESPACE = "AWS/EC2"
_RDS_NAMESPACE = "AWS/RDS"
_LAMBDA_NAMESPACE = "AWS/Lambda"
_EBS_NAMESPACE = "AWS/EBS"
_MAX_CLOUDWATCH_DATAPOINTS = 1440

MetricDefinitions = Dict[str, Tuple[str, str]]


def calculate_optimal_period(
    start_time: datetime,
    end_time: datetime,
    requested_period: Optional[int] = None,
) -> int:
    """Calculate the smallest practical CloudWatch period guaranteeing <= 1440 datapoints.

    CloudWatch GetMetricStatistics enforces a hard limit of 1440 datapoints per request.
    Tiers (when requested_period is None):
      - <= 5 days: 300 seconds (5 minutes)
      - >5 to 30 days: 1800 seconds (30 minutes)
      - >30 to 60 days: 3600 seconds (1 hour)
      - >60 days: 7200 seconds (2 hours)

    If requested_period is provided, it is used as base_period and adjusted upwards
    if it would exceed the 1440 datapoint limit.
    Ensures the final period is always at least 60s, a multiple of 60s, and
    yields <= 1440 datapoints for the requested time range.
    """
    duration_seconds = max(1, int((end_time - start_time).total_seconds()))
    days = duration_seconds / 86400.0

    if requested_period is not None and requested_period > 0:
        base_period = requested_period
    else:
        if days <= 5.0:
            base_period = 300
        elif days <= 30.0:
            base_period = 1800
        elif days <= 60.0:
            base_period = 3600
        else:
            base_period = 7200

    period = max(60, (base_period // 60) * 60)

    if duration_seconds / period > _MAX_CLOUDWATCH_DATAPOINTS:
        min_60s_units = math.ceil(duration_seconds / (_MAX_CLOUDWATCH_DATAPOINTS * 60))
        period = max(period, min_60s_units * 60)

    return period


# metric_name → (CloudWatch Statistic, expected unit)
EC2_METRIC_DEFINITIONS: MetricDefinitions = {
    "CPUUtilization": ("Average", "Percent"),
    "NetworkIn": ("Sum", "Bytes"),
    "NetworkOut": ("Sum", "Bytes"),
    "DiskReadOps": ("Sum", "Count"),
    "DiskWriteOps": ("Sum", "Count"),
}

RDS_METRIC_DEFINITIONS: MetricDefinitions = {
    "CPUUtilization": ("Average", "Percent"),
    "DatabaseConnections": ("Average", "Count"),
    "FreeableMemory": ("Average", "Bytes"),
    "ReadIOPS": ("Average", "Count/Second"),
    "WriteIOPS": ("Average", "Count/Second"),
}

LAMBDA_METRIC_DEFINITIONS: MetricDefinitions = {
    "Invocations": ("Sum", "Count"),
    "Errors": ("Sum", "Count"),
    "Duration": ("Average", "Milliseconds"),
    "Throttles": ("Sum", "Count"),
    "ConcurrentExecutions": ("Maximum", "Count"),
}

EBS_METRIC_DEFINITIONS: MetricDefinitions = {
    "VolumeReadOps": ("Sum", "Count"),
    "VolumeWriteOps": ("Sum", "Count"),
    "VolumeReadBytes": ("Sum", "Bytes"),
    "VolumeWriteBytes": ("Sum", "Bytes"),
}

DYNAMODB_METRIC_DEFINITIONS: MetricDefinitions = {
    "ConsumedReadCapacityUnits": ("Sum", "Count"),
    "ConsumedWriteCapacityUnits": ("Sum", "Count"),
    "SuccessfulRequestLatency": ("Average", "Milliseconds"),
    "SystemErrors": ("Sum", "Count"),
    "UserErrors": ("Sum", "Count"),
    "ThrottledRequests": ("Sum", "Count"),
}


class CloudWatchIntegration(BaseAWSService):
    """Regional CloudWatch wrapper for ``GetMetricStatistics`` calls."""

    calculate_optimal_period = staticmethod(calculate_optimal_period)

    def get_ec2_metric_statistics(
        self,
        *,
        instance_id: str,
        metric_name: str,
        start_time: datetime,
        end_time: datetime,
        region_name: str,
        period_seconds: Optional[int] = None,
        statistic: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch datapoints for one EC2 metric and statistic."""
        return self._get_metric_statistics(
            namespace=_EC2_NAMESPACE,
            metric_name=metric_name,
            dimensions=[{"Name": "InstanceId", "Value": instance_id}],
            metric_definitions=EC2_METRIC_DEFINITIONS,
            start_time=start_time,
            end_time=end_time,
            region_name=region_name,
            period_seconds=period_seconds,
            statistic=statistic,
            unsupported_label="EC2",
        )

    def get_ec2_instance_metrics(
        self,
        *,
        instance_id: str,
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch all requested EC2 metrics for one instance."""
        return self._fetch_resource_metrics(
            metric_definitions=EC2_METRIC_DEFINITIONS,
            metric_names=metric_names,
            fetch_one=lambda name, stat: self.get_ec2_metric_statistics(
                instance_id=instance_id,
                metric_name=name,
                start_time=start_time,
                end_time=end_time,
                region_name=region_name,
                period_seconds=period_seconds,
                statistic=stat,
            ),
        )

    def get_rds_metric_statistics(
        self,
        *,
        dimensions: List[Dict[str, str]],
        metric_name: str,
        start_time: datetime,
        end_time: datetime,
        region_name: str,
        period_seconds: Optional[int] = None,
        statistic: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch datapoints for one RDS/Aurora metric and statistic."""
        return self._get_metric_statistics(
            namespace=_RDS_NAMESPACE,
            metric_name=metric_name,
            dimensions=dimensions,
            metric_definitions=RDS_METRIC_DEFINITIONS,
            start_time=start_time,
            end_time=end_time,
            region_name=region_name,
            period_seconds=period_seconds,
            statistic=statistic,
            unsupported_label="RDS",
        )

    def get_rds_db_instance_metrics(
        self,
        *,
        db_instance_identifier: str,
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch RDS DB instance metrics (``DBInstanceIdentifier`` dimension)."""
        dimensions = [{"Name": "DBInstanceIdentifier", "Value": db_instance_identifier}]
        return self._fetch_rds_metrics(
            dimensions=dimensions,
            region_name=region_name,
            start_time=start_time,
            end_time=end_time,
            metric_names=metric_names,
            period_seconds=period_seconds,
        )

    def get_rds_db_cluster_metrics(
        self,
        *,
        db_cluster_identifier: str,
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch Aurora/RDS cluster metrics (``DBClusterIdentifier`` dimension)."""
        dimensions = [{"Name": "DBClusterIdentifier", "Value": db_cluster_identifier}]
        return self._fetch_rds_metrics(
            dimensions=dimensions,
            region_name=region_name,
            start_time=start_time,
            end_time=end_time,
            metric_names=metric_names,
            period_seconds=period_seconds,
        )

    def get_lambda_metric_statistics(
        self,
        *,
        function_name: str,
        metric_name: str,
        start_time: datetime,
        end_time: datetime,
        region_name: str,
        period_seconds: Optional[int] = None,
        statistic: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch datapoints for one Lambda metric and statistic."""
        return self._get_metric_statistics(
            namespace=_LAMBDA_NAMESPACE,
            metric_name=metric_name,
            dimensions=[{"Name": "FunctionName", "Value": function_name}],
            metric_definitions=LAMBDA_METRIC_DEFINITIONS,
            start_time=start_time,
            end_time=end_time,
            region_name=region_name,
            period_seconds=period_seconds,
            statistic=statistic,
            unsupported_label="Lambda",
        )

    def get_lambda_function_metrics(
        self,
        *,
        function_name: str,
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch all requested Lambda metrics for one function."""
        return self._fetch_resource_metrics(
            metric_definitions=LAMBDA_METRIC_DEFINITIONS,
            metric_names=metric_names,
            fetch_one=lambda name, stat: self.get_lambda_metric_statistics(
                function_name=function_name,
                metric_name=name,
                start_time=start_time,
                end_time=end_time,
                region_name=region_name,
                period_seconds=period_seconds,
                statistic=stat,
            ),
        )

    def get_ebs_metric_statistics(
        self,
        *,
        volume_id: str,
        metric_name: str,
        start_time: datetime,
        end_time: datetime,
        region_name: str,
        period_seconds: Optional[int] = None,
        statistic: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch datapoints for one EBS volume metric and statistic."""
        return self._get_metric_statistics(
            namespace=_EBS_NAMESPACE,
            metric_name=metric_name,
            dimensions=[{"Name": "VolumeId", "Value": volume_id}],
            metric_definitions=EBS_METRIC_DEFINITIONS,
            start_time=start_time,
            end_time=end_time,
            region_name=region_name,
            period_seconds=period_seconds,
            statistic=statistic,
            unsupported_label="EBS",
        )

    def get_ebs_volume_metrics(
        self,
        *,
        volume_id: str,
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch all requested EBS metrics for one volume."""
        return self._fetch_resource_metrics(
            metric_definitions=EBS_METRIC_DEFINITIONS,
            metric_names=metric_names,
            fetch_one=lambda name, stat: self.get_ebs_metric_statistics(
                volume_id=volume_id,
                metric_name=name,
                start_time=start_time,
                end_time=end_time,
                region_name=region_name,
                period_seconds=period_seconds,
                statistic=stat,
            ),
        )

    def get_dynamodb_table_metrics(
        self,
        *,
        table_name: str,
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]] = None,
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch CloudWatch metrics for one DynamoDB table."""
        return self._fetch_resource_metrics(
            metric_definitions=DYNAMODB_METRIC_DEFINITIONS,
            metric_names=metric_names,
            fetch_one=lambda name, stat: self._get_metric_statistics(
                namespace="AWS/DynamoDB",
                metric_name=name,
                dimensions=[{"Name": "TableName", "Value": table_name}],
                metric_definitions=DYNAMODB_METRIC_DEFINITIONS,
                start_time=start_time,
                end_time=end_time,
                region_name=region_name,
                period_seconds=period_seconds,
                statistic=stat,
                unsupported_label="DynamoDB",
            ),
        )

    def _fetch_rds_metrics(
        self,
        *,
        dimensions: List[Dict[str, str]],
        region_name: str,
        start_time: datetime,
        end_time: datetime,
        metric_names: Optional[List[str]],
        period_seconds: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        return self._fetch_resource_metrics(
            metric_definitions=RDS_METRIC_DEFINITIONS,
            metric_names=metric_names,
            fetch_one=lambda name, stat: self.get_rds_metric_statistics(
                dimensions=dimensions,
                metric_name=name,
                start_time=start_time,
                end_time=end_time,
                region_name=region_name,
                period_seconds=period_seconds,
                statistic=stat,
            ),
        )

    def _get_metric_statistics(
        self,
        *,
        namespace: str,
        metric_name: str,
        dimensions: List[Dict[str, str]],
        metric_definitions: MetricDefinitions,
        start_time: datetime,
        end_time: datetime,
        region_name: str,
        period_seconds: Optional[int] = None,
        statistic: Optional[str] = None,
        unsupported_label: str = "AWS",
    ) -> List[Dict[str, Any]]:
        if metric_name not in metric_definitions:
            raise ValueError(f"Unsupported {unsupported_label} metric: {metric_name}")

        stat, _unit = metric_definitions[metric_name]
        if statistic is not None:
            stat = statistic

        start = self._ensure_utc(start_time)
        end = self._ensure_utc(end_time)
        effective_period = self.calculate_optimal_period(start, end, period_seconds)

        def _operation() -> List[Dict[str, Any]]:
            client = self._get_client("cloudwatch", region_name=region_name)
            response = client.get_metric_statistics(
                Namespace=namespace,
                MetricName=metric_name,
                Dimensions=dimensions,
                StartTime=start,
                EndTime=end,
                Period=effective_period,
                Statistics=[stat],
            )
            datapoints = response.get("Datapoints", [])
            return sorted(datapoints, key=lambda dp: dp["Timestamp"])

        return self._execute_with_error_handling(
            _operation,
            service="cloudwatch",
            operation="get_metric_statistics",
            default_message=f"Failed to fetch CloudWatch metric {metric_name}",
        )

    @staticmethod
    def _fetch_resource_metrics(
        *,
        metric_definitions: MetricDefinitions,
        metric_names: Optional[List[str]],
        fetch_one,
    ) -> List[Dict[str, Any]]:
        names = metric_names or list(metric_definitions.keys())
        results: List[Dict[str, Any]] = []

        for metric_name in names:
            statistic, unit = metric_definitions[metric_name]
            raw_points = fetch_one(metric_name, statistic)
            results.append(
                {
                    "metric_name": metric_name,
                    "statistic": statistic,
                    "unit": unit,
                    "datapoints": raw_points,
                }
            )

        return results

    @staticmethod
    def parse_datapoint_value(datapoint: Dict[str, Any], statistic: str) -> Optional[Decimal]:
        """Extract the numeric value for a statistic key, or None if absent."""
        raw = datapoint.get(statistic)
        if raw is None:
            return None
        return Decimal(str(raw))

    @staticmethod
    def _ensure_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
