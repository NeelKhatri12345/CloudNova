"""
Unit tests for InventoryService sync_inventory region-scoped and global resource pruning.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.aws_account import AWSAccount
from app.models.user import User
from app.schemas.inventory import InventoryResource, ResourceType
from app.services.inventory_collector_runner import InventoryCollectionResult
from app.services.inventory_service import InventoryService


@pytest.mark.asyncio
async def test_sync_inventory_prunes_correctly_for_regional_and_global_resources():
    session = AsyncMock()
    service = InventoryService(session)

    user = MagicMock(spec=User)
    user.id = 1

    account = MagicMock(spec=AWSAccount)
    account.id = 42
    account.aws_account_id = "123456789012"
    account.role_arn = "arn:aws:iam::123456789012:role/Role"
    account.default_region = "ap-south-1"
    account.is_active = True

    service.aws_accounts_repo.get_by_id_for_user = AsyncMock(return_value=account)
    service.cloud_resource_repo.get_existing_keys = AsyncMock(return_value=set())
    service.cloud_resource_repo.bulk_upsert_raw = AsyncMock(return_value=2)
    service.cloud_resource_repo.delete_stale = AsyncMock(return_value=0)

    # Setup mock result of collection
    resources = [
        InventoryResource(
            resource_id="i-1",
            resource_type=ResourceType.EC2_INSTANCE,
            region="us-east-1",
        ),
        InventoryResource(
            resource_id="bucket-1",
            resource_type=ResourceType.S3_BUCKET,
            region="eu-west-1",
        ),
    ]
    successful_regions_by_type = {
        ResourceType.EC2_INSTANCE.value: ["us-east-1"],
        ResourceType.S3_BUCKET.value: ["ap-south-1"],  # Global collector uses default region
    }
    mock_result = InventoryCollectionResult(
        resources=resources,
        errors=[],
        regions_scanned=["us-east-1"],
        default_region="ap-south-1",
        successful_regions_by_type=successful_regions_by_type,
    )

    with patch(
        "app.services.inventory_service.collect_account_inventory",
        return_value=mock_result,
    ):
        await service.sync_inventory(user, 42)

    # Verify key fetching and bulk upsert calls
    service.cloud_resource_repo.get_existing_keys.assert_called_once_with(account.id)
    service.cloud_resource_repo.bulk_upsert_raw.assert_called_once()
    upserted_rows = service.cloud_resource_repo.bulk_upsert_raw.call_args[0][0]
    assert len(upserted_rows) == 2
    assert upserted_rows[0]["resource_id"] == "i-1"
    assert upserted_rows[0]["resource_type"] == ResourceType.EC2_INSTANCE.value
    assert upserted_rows[1]["resource_id"] == "bucket-1"
    assert upserted_rows[1]["resource_type"] == ResourceType.S3_BUCKET.value

    # Verify delete_stale calls
    # For EC2 (regional): should prune in scanned regions ["us-east-1"]
    service.cloud_resource_repo.delete_stale.assert_any_call(
        account.id,
        ResourceType.EC2_INSTANCE.value,
        ["i-1"],
        regions=["us-east-1"],
        auto_commit=False,
    )
    # For S3 (global): should prune globally (regions=None)
    service.cloud_resource_repo.delete_stale.assert_any_call(
        account.id,
        ResourceType.S3_BUCKET.value,
        ["bucket-1"],
        regions=None,
        auto_commit=False,
    )


@pytest.mark.asyncio
async def test_sync_inventory_persists_lambda_resources():
    session = AsyncMock()
    service = InventoryService(session)

    user = MagicMock(spec=User)
    user.id = 1

    account = MagicMock(spec=AWSAccount)
    account.id = 42
    account.aws_account_id = "123456789012"
    account.role_arn = "arn:aws:iam::123456789012:role/Role"
    account.default_region = "ap-south-1"
    account.is_active = True

    service.aws_accounts_repo.get_by_id_for_user = AsyncMock(return_value=account)
    service.cloud_resource_repo.get_existing_keys = AsyncMock(return_value=set())
    service.cloud_resource_repo.bulk_upsert_raw = AsyncMock(return_value=1)
    service.cloud_resource_repo.delete_stale = AsyncMock(return_value=0)

    resources = [
        InventoryResource(
            resource_id="my-fn",
            resource_type=ResourceType.LAMBDA_FUNCTION,
            name="my-fn",
            region="us-east-1",
            status="Active",
            arn="arn:aws:lambda:us-east-1:123456789012:function:my-fn",
        ),
    ]
    mock_result = InventoryCollectionResult(
        resources=resources,
        errors=[],
        regions_scanned=["us-east-1"],
        default_region="ap-south-1",
        successful_regions_by_type={
            ResourceType.LAMBDA_FUNCTION.value: ["us-east-1"],
        },
    )

    with patch(
        "app.services.inventory_service.collect_account_inventory",
        return_value=mock_result,
    ):
        response = await service.sync_inventory(user, 42)

    upserted_rows = service.cloud_resource_repo.bulk_upsert_raw.call_args[0][0]
    assert upserted_rows[0]["resource_id"] == "my-fn"
    assert upserted_rows[0]["resource_type"] == "lambda:function"
    assert upserted_rows[0]["service"] == "lambda"
    assert upserted_rows[0]["region"] == "us-east-1"
    assert response.total_resources == 1
    assert response.by_service[0].resource_type == "lambda:function"
    assert response.by_service[0].count == 1
