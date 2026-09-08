"""Unit tests for ResourceIntelligenceService."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.schemas.cost_correlation import CostAttributionLevel, CorrelatedResourceCost
from app.schemas.ec2_metrics import EC2MetricsResponse
from app.schemas.inventory import ResourceType
from app.schemas.resource_intelligence import DataSourceStatus
from app.services.resource_intelligence_service import ResourceIntelligenceService

_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7
_COST_START = date(2026, 7, 1)
_COST_END = date(2026, 7, 31)
_METRICS_START = datetime(2026, 7, 1, 0, 0, 0, tzinfo=timezone.utc)
_METRICS_END = datetime(2026, 7, 8, 0, 0, 0, tzinfo=timezone.utc)


def _mock_account():
    account = MagicMock()
    account.id = _ACCOUNT_DB_ID
    account.aws_account_id = _AWS_ACCOUNT_ID
    account.role_arn = f"arn:aws:iam::{_AWS_ACCOUNT_ID}:role/CloudNovaReader"
    account.is_active = True
    return account


def _mock_resource(
    *,
    resource_id: str = "i-abc",
    resource_type: str = ResourceType.EC2_INSTANCE.value,
    service: str = "ec2",
    region: str = "us-east-1",
    is_default: bool = False,
):
    resource = MagicMock()
    resource.resource_id = resource_id
    resource.resource_type = resource_type
    resource.service = service
    resource.region = region
    resource.status = "running"
    resource.resource_metadata = {"billable": True, "is_default": is_default}
    return resource


def _correlated_cost(resource_id: str, resource_type: str, amount: str = "10.00"):
    return CorrelatedResourceCost(
        account_id=_ACCOUNT_DB_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        resource_id=resource_id,
        resource_type=resource_type,
        service="ec2",
        region="us-east-1",
        status="running",
        cost=Decimal(amount),
        currency="USD",
        attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
        pool_service="ec2",
        pool_region="us-east-1",
        pool_total=Decimal("20.00"),
        resources_in_pool=2,
    )


def _ec2_metrics_response(resource_id: str):
    from app.schemas.ec2_metrics import EC2MetricRecord

    return EC2MetricsResponse(
        account_id=_ACCOUNT_DB_ID,
        aws_account_id=_AWS_ACCOUNT_ID,
        resource_id=resource_id,
        region="us-east-1",
        start_time=_METRICS_START,
        end_time=_METRICS_END,
        records=[
            EC2MetricRecord(
                account_id=_ACCOUNT_DB_ID,
                resource_id=resource_id,
                region="us-east-1",
                metric_name="CPUUtilization",
                timestamp=_METRICS_START,
                value=Decimal("25.0"),
                unit="Percent",
                statistic="Average",
            )
        ],
        metrics_requested=["CPUUtilization"],
        metrics_with_data=["CPUUtilization"],
        metrics_without_data=[],
    )


@pytest.fixture()
def service():
    svc = ResourceIntelligenceService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    svc.inventory_repo = MagicMock()
    svc.cost_correlation = MagicMock()
    svc.ec2_metrics = MagicMock()
    svc.ebs_metrics = MagicMock()
    svc.rds_metrics = MagicMock()
    svc.lambda_metrics = MagicMock()
    return svc


class TestCompleteIntelligence:
    @pytest.mark.asyncio
    async def test_combines_inventory_cost_and_metrics(self, service):
        ec2 = _mock_resource(resource_id="i-abc")
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2])

        correlation = MagicMock()
        correlation.resources = [
            _correlated_cost("i-abc", ResourceType.EC2_INSTANCE.value)
        ]
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)
        service.ec2_metrics.get_instance_metrics = AsyncMock(
            return_value=_ec2_metrics_response("i-abc")
        )

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.total == 1
        record = result.resources[0]
        assert record.cost == Decimal("10.00")
        assert record.currency == "USD"
        assert record.cost_attribution == CostAttributionLevel.SERVICE_REGION_ALLOCATED
        assert record.metrics.status == DataSourceStatus.AVAILABLE
        assert len(record.metrics.records) == 1


class TestMissingCost:
    @pytest.mark.asyncio
    async def test_missing_cost_is_null_not_zero(self, service):
        ec2 = _mock_resource(resource_id="i-nocost")
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2])

        correlation = MagicMock()
        correlation.resources = []
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)
        service.ec2_metrics.get_instance_metrics = AsyncMock(
            return_value=_ec2_metrics_response("i-nocost")
        )

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.resources[0].cost is None
        assert result.resources[0].cost_attribution == CostAttributionLevel.NONE

    @pytest.mark.asyncio
    async def test_cost_source_failure_marks_unavailable(self, service):
        ec2 = _mock_resource(resource_id="i-abc")
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2])
        service.cost_correlation.get_correlation = AsyncMock(
            side_effect=HTTPException(status_code=502, detail="Cost Explorer API error")
        )
        service.ec2_metrics.get_instance_metrics = AsyncMock(
            return_value=_ec2_metrics_response("i-abc")
        )

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.resources[0].cost is None
        assert result.resources[0].cost_detail.status == DataSourceStatus.UNAVAILABLE
        assert result.resources[0].metrics.status == DataSourceStatus.AVAILABLE


class TestMissingMetrics:
    @pytest.mark.asyncio
    async def test_missing_metrics_are_empty_not_zero(self, service):
        ec2 = _mock_resource(resource_id="i-abc")
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2])

        correlation = MagicMock()
        correlation.resources = [
            _correlated_cost("i-abc", ResourceType.EC2_INSTANCE.value)
        ]
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)
        service.ec2_metrics.get_instance_metrics = AsyncMock(
            return_value=EC2MetricsResponse(
                account_id=_ACCOUNT_DB_ID,
                aws_account_id=_AWS_ACCOUNT_ID,
                resource_id="i-abc",
                region="us-east-1",
                start_time=_METRICS_START,
                end_time=_METRICS_END,
                records=[],
                metrics_requested=["CPUUtilization"],
                metrics_with_data=[],
                metrics_without_data=["CPUUtilization"],
            )
        )

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.resources[0].metrics.records == []
        assert result.resources[0].metrics.metrics_without_data == ["CPUUtilization"]


class TestFailedMetrics:
    @pytest.mark.asyncio
    async def test_metrics_failure_does_not_fail_resource(self, service):
        ec2 = _mock_resource(resource_id="i-fail")
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2])

        correlation = MagicMock()
        correlation.resources = [
            _correlated_cost("i-fail", ResourceType.EC2_INSTANCE.value)
        ]
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)
        service.ec2_metrics.get_instance_metrics = AsyncMock(
            side_effect=HTTPException(status_code=502, detail="CloudWatch API error")
        )

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.total == 1
        assert result.resources[0].cost == Decimal("10.00")
        assert result.resources[0].metrics.status == DataSourceStatus.UNAVAILABLE
        assert "CloudWatch" in (result.resources[0].metrics.error or "")


class TestFilters:
    @pytest.mark.asyncio
    async def test_passes_filters_to_inventory_repo(self, service):
        service.inventory_repo.list_by_account = AsyncMock(return_value=[])
        service.cost_correlation.get_correlation = AsyncMock(
            return_value=MagicMock(resources=[])
        )

        await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
            resource_type=ResourceType.LAMBDA_FUNCTION.value,
            service="lambda",
            region="eu-west-1",
        )

        service.inventory_repo.list_by_account.assert_awaited_once_with(
            _ACCOUNT_DB_ID,
            resource_type=ResourceType.LAMBDA_FUNCTION.value,
            service="lambda",
            region="eu-west-1",
        )

    @pytest.mark.asyncio
    async def test_excludes_default_resources(self, service):
        default_ec2 = _mock_resource(resource_id="i-default", is_default=True)
        service.inventory_repo.list_by_account = AsyncMock(return_value=[default_ec2])
        service.cost_correlation.get_correlation = AsyncMock(
            return_value=MagicMock(resources=[])
        )

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.total == 0

    @pytest.mark.asyncio
    async def test_unsupported_resource_type_filter_returns_empty(self, service):
        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
            resource_type="s3:bucket",
        )

        assert result.total == 0
        service.inventory_repo.list_by_account.assert_not_called()


class TestMultiResourceAndSessionReuse:
    @pytest.mark.asyncio
    async def test_reuses_session_and_passes_resolved_objects_to_all_resources(self, service):
        ec2 = _mock_resource(resource_id="i-111", resource_type=ResourceType.EC2_INSTANCE.value)
        ebs = _mock_resource(resource_id="vol-222", resource_type=ResourceType.EBS_VOLUME.value, service="ebs")
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2, ebs])

        correlation = MagicMock()
        correlation.resources = [
            _correlated_cost("i-111", ResourceType.EC2_INSTANCE.value),
            _correlated_cost("vol-222", ResourceType.EBS_VOLUME.value),
        ]
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)

        service.ec2_metrics.get_instance_metrics = AsyncMock(
            return_value=_ec2_metrics_response("i-111")
        )
        service.ebs_metrics.get_volume_metrics = AsyncMock(
            return_value=_ec2_metrics_response("vol-222")
        )

        with patch("app.services.resource_intelligence_service.build_shared_fetcher") as mock_build_fetcher:
            dummy_fetcher = MagicMock()
            mock_build_fetcher.return_value = dummy_fetcher

            result = await service.get_resources(
                _USER_ID,
                _ACCOUNT_DB_ID,
                cost_start_date=_COST_START,
                cost_end_date=_COST_END,
                metrics_start_time=_METRICS_START,
                metrics_end_time=_METRICS_END,
            )

            # Verified: build_shared_fetcher called once for the account
            mock_build_fetcher.assert_called_once()
            
            # Verified: both metrics services received the shared_fetcher and pre-resolved account/resource
            ec2_call_kwargs = service.ec2_metrics.get_instance_metrics.call_args.kwargs
            assert ec2_call_kwargs["shared_fetcher"] == dummy_fetcher
            assert ec2_call_kwargs["resource"] == ec2
            assert ec2_call_kwargs["account"].id == _ACCOUNT_DB_ID

            ebs_call_kwargs = service.ebs_metrics.get_volume_metrics.call_args.kwargs
            assert ebs_call_kwargs["shared_fetcher"] == dummy_fetcher
            assert ebs_call_kwargs["resource"] == ebs
            assert ebs_call_kwargs["account"].id == _ACCOUNT_DB_ID

        assert result.total == 2
        assert all(r.metrics.status == DataSourceStatus.AVAILABLE for r in result.resources)


class TestFailureIsolation:
    @pytest.mark.asyncio
    async def test_one_resource_failure_does_not_abort_other_resources(self, service):
        ec2_ok = _mock_resource(resource_id="i-good", resource_type=ResourceType.EC2_INSTANCE.value)
        ec2_fail = _mock_resource(resource_id="i-bad", resource_type=ResourceType.EC2_INSTANCE.value)
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2_ok, ec2_fail])

        correlation = MagicMock()
        correlation.resources = [
            _correlated_cost("i-good", ResourceType.EC2_INSTANCE.value),
            _correlated_cost("i-bad", ResourceType.EC2_INSTANCE.value),
        ]
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)

        async def _mock_ec2_metrics(user_id, account_id, resource_id, *args, **kwargs):
            if resource_id == "i-bad":
                raise HTTPException(status_code=502, detail="CloudWatch API error on i-bad")
            return _ec2_metrics_response("i-good")

        service.ec2_metrics.get_instance_metrics = AsyncMock(side_effect=_mock_ec2_metrics)

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.total == 2
        res_good = next(r for r in result.resources if r.resource_id == "i-good")
        res_bad = next(r for r in result.resources if r.resource_id == "i-bad")

        assert res_good.metrics.status == DataSourceStatus.AVAILABLE
        assert len(res_good.metrics.records) == 1
        assert res_bad.metrics.status == DataSourceStatus.UNAVAILABLE
        assert "CloudWatch API error" in (res_bad.metrics.error or "")

    @pytest.mark.asyncio
    async def test_unhandled_exception_in_one_task_is_isolated(self, service):
        ec2_ok = _mock_resource(resource_id="i-ok", resource_type=ResourceType.EC2_INSTANCE.value)
        ec2_crash = _mock_resource(resource_id="i-crash", resource_type=ResourceType.EC2_INSTANCE.value)
        service.inventory_repo.list_by_account = AsyncMock(return_value=[ec2_ok, ec2_crash])

        correlation = MagicMock()
        correlation.resources = [
            _correlated_cost("i-ok", ResourceType.EC2_INSTANCE.value),
            _correlated_cost("i-crash", ResourceType.EC2_INSTANCE.value),
        ]
        service.cost_correlation.get_correlation = AsyncMock(return_value=correlation)

        async def _mock_ec2_metrics(user_id, account_id, resource_id, *args, **kwargs):
            if resource_id == "i-crash":
                raise RuntimeError("Unexpected internal bug in metric parser")
            return _ec2_metrics_response("i-ok")

        service.ec2_metrics.get_instance_metrics = AsyncMock(side_effect=_mock_ec2_metrics)

        result = await service.get_resources(
            _USER_ID,
            _ACCOUNT_DB_ID,
            cost_start_date=_COST_START,
            cost_end_date=_COST_END,
            metrics_start_time=_METRICS_START,
            metrics_end_time=_METRICS_END,
        )

        assert result.total == 2
        res_ok = next(r for r in result.resources if r.resource_id == "i-ok")
        res_crash = next(r for r in result.resources if r.resource_id == "i-crash")

        assert res_ok.metrics.status == DataSourceStatus.AVAILABLE
        assert res_crash.metrics.status == DataSourceStatus.UNAVAILABLE
        assert "Unexpected internal bug" in (res_crash.metrics.error or "")
