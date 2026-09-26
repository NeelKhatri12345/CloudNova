"""
Unit tests for CostCorrelationService.

Uses mocked repositories — no real database or AWS calls.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.models.enums import CostGranularity
from app.schemas.cost_correlation import CostAttributionLevel
from app.schemas.inventory import ResourceType
from app.services.cost_correlation_service import CostCorrelationService

_START = date(2026, 7, 1)
_END = date(2026, 7, 31)
_ACCOUNT_DB_ID = 5
_AWS_ACCOUNT_ID = "123456789012"
_USER_ID = 7


def _mock_account():
    account = MagicMock()
    account.id = _ACCOUNT_DB_ID
    account.aws_account_id = _AWS_ACCOUNT_ID
    account.is_active = True
    return account


def _mock_cost_row(
    *,
    service_name: str,
    region: str,
    amount: str,
    usage_date: date = _START,
):
    row = MagicMock()
    row.service_name = service_name
    row.region = region
    row.amount = Decimal(amount)
    row.currency = "USD"
    row.usage_date = usage_date
    row.granularity = CostGranularity.DAILY
    return row


def _mock_resource(
    *,
    resource_id: str,
    resource_type: str,
    service: str,
    region: str,
    billable: bool = True,
    is_default: bool = False,
    status: str = "running",
):
    resource = MagicMock()
    resource.resource_id = resource_id
    resource.resource_type = resource_type
    resource.service = service
    resource.region = region
    resource.status = status
    resource.resource_metadata = {
        "billable": billable,
        "is_default": is_default,
        "is_aws_managed": is_default,
    }
    return resource


@pytest.fixture()
def service():
    svc = CostCorrelationService(MagicMock())
    svc.accounts_repo = MagicMock()
    svc.accounts_repo.get_by_id_for_user = AsyncMock(return_value=_mock_account())
    svc.cost_repo = MagicMock()
    svc.inventory_repo = MagicMock()
    return svc


class TestRegionalAllocation:
    @pytest.mark.asyncio
    async def test_splits_ec2_cost_equally_between_instances(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon Elastic Compute Cloud - Compute",
                    region="us-east-1",
                    amount="100.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="i-aaa",
                    resource_type=ResourceType.EC2_INSTANCE.value,
                    service="ec2",
                    region="us-east-1",
                ),
                _mock_resource(
                    resource_id="i-bbb",
                    resource_type=ResourceType.EC2_INSTANCE.value,
                    service="ec2",
                    region="us-east-1",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        allocated = [
            r
            for r in result.resources
            if r.attribution == CostAttributionLevel.SERVICE_REGION_ALLOCATED
        ]
        assert len(allocated) == 2
        assert allocated[0].cost == Decimal("50.0000")
        assert allocated[1].cost == Decimal("50.0000")
        assert allocated[0].pool_total == Decimal("100.00")
        assert allocated[0].resources_in_pool == 2
        assert result.summary.allocated_cost == Decimal("100.0000")
        assert result.summary.unattributed_cost == Decimal("0")

    @pytest.mark.asyncio
    async def test_allocates_ebs_cost_from_ec2_other_service_name(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="EC2 - Other",
                    region="us-east-1",
                    amount="80.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="vol-aaa",
                    resource_type=ResourceType.EBS_VOLUME.value,
                    service="ebs",
                    region="us-east-1",
                ),
                _mock_resource(
                    resource_id="vol-bbb",
                    resource_type=ResourceType.EBS_VOLUME.value,
                    service="ebs",
                    region="us-east-1",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        allocated = [
            r
            for r in result.resources
            if r.attribution == CostAttributionLevel.SERVICE_REGION_ALLOCATED
        ]
        assert len(allocated) == 2
        assert allocated[0].cost == Decimal("40.0000")
        assert allocated[1].cost == Decimal("40.0000")
        assert allocated[0].pool_service == "ebs"
        assert allocated[0].pool_region == "us-east-1"
        assert allocated[0].pool_total == Decimal("80.00")
        assert allocated[0].resources_in_pool == 2
        assert result.summary.allocated_cost == Decimal("80.0000")


class TestGlobalServices:
    @pytest.mark.asyncio
    async def test_cloudfront_empty_ce_region_matches_global_inventory(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon CloudFront",
                    region="",
                    amount="42.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="E123456",
                    resource_type=ResourceType.CLOUDFRONT_DISTRIBUTION.value,
                    service="cloudfront",
                    region="global",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert len(result.resources) == 1
        assert result.resources[0].cost == Decimal("42.0000")
        assert result.resources[0].pool_region == "global"
        assert result.unmatched_costs == []

    @pytest.mark.asyncio
    async def test_s3_empty_ce_region_matches_regional_s3_inventory(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon Simple Storage Service",
                    region="",
                    amount="30.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="bucket-east",
                    resource_type=ResourceType.S3_BUCKET.value,
                    service="s3",
                    region="us-east-1",
                ),
                _mock_resource(
                    resource_id="bucket-west",
                    resource_type=ResourceType.S3_BUCKET.value,
                    service="s3",
                    region="us-west-2",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        allocated = [
            r
            for r in result.resources
            if r.attribution == CostAttributionLevel.SERVICE_REGION_ALLOCATED
        ]
        assert len(allocated) == 2
        assert allocated[0].cost == Decimal("15.0000")
        assert allocated[1].cost == Decimal("15.0000")
        assert allocated[0].pool_service == "s3"
        assert allocated[0].pool_region == "global"
        assert allocated[0].pool_total == Decimal("30.00")
        assert allocated[0].resources_in_pool == 2
        assert result.summary.allocated_cost == Decimal("30.0000")
        assert result.summary.unattributed_cost == Decimal("0")
        assert result.unmatched_costs == []

    @pytest.mark.asyncio
    async def test_s3_noregion_ce_region_matches_s3_inventory(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon S3",
                    region="NoRegion",
                    amount="50.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="bucket-single",
                    resource_type=ResourceType.S3_BUCKET.value,
                    service="s3",
                    region="ap-south-1",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert len(result.resources) == 1
        assert result.resources[0].cost == Decimal("50.0000")
        assert result.resources[0].pool_service == "s3"
        assert result.resources[0].pool_region == "global"
        assert result.unmatched_costs == []


class TestNullCostResources:
    @pytest.mark.asyncio
    async def test_resource_without_cost_data_has_null_cost(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(return_value=[])
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="i-lonely",
                    resource_type=ResourceType.EC2_INSTANCE.value,
                    service="ec2",
                    region="us-east-1",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert result.resources[0].cost is None
        assert result.resources[0].attribution == CostAttributionLevel.NONE
        assert result.unmatched_resources[0].reason == "no_cost_data"

    @pytest.mark.asyncio
    async def test_non_billable_resource_has_null_cost(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon Virtual Private Cloud",
                    region="us-east-1",
                    amount="0.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="vpc-1",
                    resource_type=ResourceType.VPC.value,
                    service="vpc",
                    region="us-east-1",
                    billable=False,
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert result.resources[0].cost is None
        assert result.unmatched_resources[0].reason == "non_billable"

    @pytest.mark.asyncio
    async def test_zero_cost_pool_remains_null_cost_and_no_attribution(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon Elastic Compute Cloud - Compute",
                    region="us-east-1",
                    amount="0.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="i-free",
                    resource_type=ResourceType.EC2_INSTANCE.value,
                    service="ec2",
                    region="us-east-1",
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert result.resources[0].cost is None
        assert result.resources[0].attribution == CostAttributionLevel.NONE
        assert result.unmatched_resources[0].reason == "no_cost_data"


class TestUnmatchedCosts:
    @pytest.mark.asyncio
    async def test_cost_without_matching_resources_is_unmatched(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Amazon Elastic Compute Cloud - Compute",
                    region="eu-west-1",
                    amount="75.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(return_value=[])

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert len(result.unmatched_costs) == 1
        assert result.unmatched_costs[0].reason == "no_matching_resources"
        assert result.unmatched_costs[0].cost == Decimal("75.00")
        assert result.summary.unattributed_cost == Decimal("75.00")

    @pytest.mark.asyncio
    async def test_unmapped_ce_service_is_unmatched(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(
            return_value=[
                _mock_cost_row(
                    service_name="Mystery Vendor Service",
                    region="us-east-1",
                    amount="10.00",
                ),
            ]
        )
        service.inventory_repo.list_by_account = AsyncMock(return_value=[])

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert len(result.unmatched_costs) == 1
        assert result.unmatched_costs[0].reason == "unmapped_service"
        assert result.unmatched_costs[0].inventory_service is None


class TestAccountGuard:
    @pytest.mark.asyncio
    async def test_missing_account_raises_404(self, service):
        service.accounts_repo.get_by_id_for_user = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await service.get_correlation(_USER_ID, _ACCOUNT_DB_ID, _START, _END)

        assert exc_info.value.status_code == 404


class TestDefaultResourceExclusion:
    @pytest.mark.asyncio
    async def test_default_resources_are_excluded(self, service):
        service.cost_repo.list_all_by_date_range = AsyncMock(return_value=[])
        service.inventory_repo.list_by_account = AsyncMock(
            return_value=[
                _mock_resource(
                    resource_id="vpc-default",
                    resource_type=ResourceType.VPC.value,
                    service="vpc",
                    region="us-east-1",
                    billable=False,
                    is_default=True,
                ),
            ]
        )

        result = await service.get_correlation(
            _USER_ID,
            _ACCOUNT_DB_ID,
            _START,
            _END,
        )

        assert result.resources == []
        assert result.summary.resource_count == 0
