"""
Inventory service – collects AWS resources, persists them into cloud_resources,
and returns grouped views.
"""
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.logging import get_logger
from app.integrations.aws import AWSClientFactory, AWSSessionManager
from app.integrations.aws.collectors import ALL_COLLECTORS
from app.models.aws_account import AWSAccount
from app.models.user import User
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.inventory_repository import CloudResourceRepository
from app.schemas.inventory import (
    RESOURCE_TYPE_BILLABLE_MAP,
    RESOURCE_TYPE_CATEGORY_MAP,
    RESOURCE_TYPE_SERVICE_MAP,
    CloudResourceRead,
    GroupedInventoryResponse,
    InventoryItemRead,
    InventoryResource,
    InventoryResponse,
    InventorySyncResponse,
    ResourceType,
    ServiceGroup,
    ServiceSummary,
)
from app.services.inventory_collector_runner import collect_account_inventory

logger = get_logger(__name__)


def _service_from_resource_type(resource_type: str) -> str:
    """Map a resource_type string to its correct semantic service name.

    Uses an explicit lookup table (RESOURCE_TYPE_SERVICE_MAP) rather than
    splitting on ':' and taking the prefix.  This prevents networking resources
    that use the EC2 API (ec2:vpc, ec2:subnet, ec2:security-group, etc.) from
    being incorrectly labelled as "ec2".

    Falls back to prefix-split only for unrecognised types added by future
    collectors that haven't been added to the map yet.

    Examples:
        "ec2:instance"      -> "ec2"
        "ec2:vpc"           -> "vpc"   (NOT "ec2")
        "ec2:subnet"        -> "vpc"   (NOT "ec2")
        "ec2:security-group"-> "security-group"  (NOT "ec2")
        "ec2:eip"           -> "networking"  (NOT "ec2")
        "ec2:nat-gateway"   -> "networking"  (NOT "ec2")
        "elbv2:load-balancer"-> "networking"
        "s3:bucket"         -> "s3"
        "lambda:function"   -> "lambda"
    """
    if resource_type in RESOURCE_TYPE_SERVICE_MAP:
        return RESOURCE_TYPE_SERVICE_MAP[resource_type]
    # Fallback for future collectors not yet in the map
    logger.warning(
        "resource_type %r not found in RESOURCE_TYPE_SERVICE_MAP; "
        "falling back to prefix split.  Add it to schemas/inventory.py.",
        resource_type,
    )
    return resource_type.split(":")[0] if ":" in resource_type else resource_type


class InventoryService:
    """Collect, persist, and query AWS resource inventory."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.aws_accounts_repo = AWSAccountRepository(session)
        self.cloud_resource_repo = CloudResourceRepository(session)
        self.session_manager = AWSSessionManager()
        self.client_factory = AWSClientFactory(self.session_manager)

    # ==================================================================
    # Live scan (no persistence) — existing endpoint
    # ==================================================================
    async def collect_inventory(
        self,
        user: User,
        account_id: int,
        *,
        resource_types: Optional[List[ResourceType]] = None,
        region_override: Optional[str] = None,
    ) -> InventoryResponse:
        """Run collectors and return results *without* persisting."""
        account = await self._get_verified_account(user.id, account_id)
        result = await run_blocking(
            collect_account_inventory,
            account,
            resource_types=resource_types,
            region_override=region_override,
        )
        return InventoryResponse(
            aws_account_id=account.aws_account_id,
            region=result.default_region,
            regions_scanned=len(result.regions_scanned),
            regions=result.regions_scanned,
            collected_at=datetime.now(timezone.utc),
            resources=result.resources,
            total=len(result.resources),
            errors=result.errors,
        )

    # ==================================================================
    # POST /inventory/sync — collect + save + return summary
    # ==================================================================
    async def sync_inventory(
        self,
        user: User,
        account_id: int,
        *,
        resource_types: Optional[List[ResourceType]] = None,
        region_override: Optional[str] = None,
    ) -> InventorySyncResponse:
        """Collect resources from AWS, upsert into cloud_resources, prune
        stale rows, and return a summary."""
        account = await self._get_verified_account(user.id, account_id)

        result = await run_blocking(
            collect_account_inventory,
            account,
            resource_types=resource_types,
            region_override=region_override,
        )

        now = datetime.now(timezone.utc)
        created = 0
        updated = 0
        type_counts: Dict[str, int] = defaultdict(int)
        seen_ids_by_type: Dict[str, List[str]] = defaultdict(list)
        rows_to_upsert = []

        # Fetch all existing resource keys for the account in a single query
        existing_keys = await self.cloud_resource_repo.get_existing_keys(account.id)

        for res in result.resources:
            rtype = res.resource_type.value
            type_counts[rtype] += 1
            seen_ids_by_type[rtype].append(res.resource_id)

            if (res.resource_id, rtype) in existing_keys:
                updated += 1
            else:
                created += 1

            data = self._resource_to_row(account, res, now)
            rows_to_upsert.append(data)

        # Bulk upsert all collected resources
        if rows_to_upsert:
            await self.cloud_resource_repo.bulk_upsert_raw(rows_to_upsert)

        # Prune stale resources for each collected type
        from app.integrations.aws.collectors import GLOBAL_COLLECTORS
        global_types = {cls.resource_type.value for cls in GLOBAL_COLLECTORS}

        deleted = 0
        collector_types = (
            [rt.value for rt in resource_types]
            if resource_types
            else [cls.resource_type.value for cls in ALL_COLLECTORS]
        )
        for rtype in collector_types:
            if rtype in global_types:
                regions_to_prune = None
            else:
                regions_to_prune = result.successful_regions_by_type.get(rtype, [])
                if not regions_to_prune:
                    # If we didn't successfully scan any regions for this regional type, do not prune
                    continue

            removed = await self.cloud_resource_repo.delete_stale(
                account.id,
                rtype,
                seen_ids_by_type.get(rtype, []),
                regions=regions_to_prune,
                auto_commit=False,
            )
            deleted += removed

        # Commit all database changes (upserts + deletions) in a single transaction
        await self.session.commit()

        return InventorySyncResponse(
            aws_account_id=account.aws_account_id,
            region=result.default_region,
            regions_scanned=len(result.regions_scanned),
            regions=result.regions_scanned,
            synced_at=now,
            total_resources=len(result.resources),
            created=created,
            updated=updated,
            deleted=deleted,
            by_service=[
                ServiceSummary(resource_type=rt, count=cnt)
                for rt, cnt in sorted(type_counts.items())
            ],
            errors=result.errors,
        )

    # ==================================================================
    # GET /inventory — grouped read from database
    # ==================================================================
    async def get_grouped_inventory(
        self,
        user: User,
        *,
        resource_type: Optional[str] = None,
        scope: str = "user",
        include_default: bool = False,
    ) -> GroupedInventoryResponse:
        """Return all persisted cloud resources for the user, grouped by
        resource_type.

        `scope` controls resource classification filtering:
          - 'user' (default): returns user-created resources, excludes AWS default/system constructs.
          - 'default': returns ONLY AWS default/system constructs (default VPCs, default subnets, default security groups).
          - 'all': returns both user and default resources.
        """
        if scope == "user" and include_default:
            scope = "all"

        accounts = await self.aws_accounts_repo.list_by_user_id(
            user.id, active_only=True,
        )
        if not accounts:
            return GroupedInventoryResponse(total=0, services=[], hidden_default_count=0)

        account_ids = [a.id for a in accounts]

        items = await self.cloud_resource_repo.list_by_user_accounts(
            account_ids,
            resource_type=resource_type,
        )

        hidden_default_count = 0
        filtered_items: List[Any] = []

        for item in items:
            meta = item.resource_metadata or {}
            is_def = bool(meta.get("is_default", False) or meta.get("is_aws_managed", False))
            if is_def:
                hidden_default_count += 1

            if scope == "user" and not is_def:
                filtered_items.append(item)
            elif scope == "default" and is_def:
                filtered_items.append(item)
            elif scope == "all":
                filtered_items.append(item)

        # Group items by resource_type
        groups: Dict[str, List[CloudResourceRead]] = defaultdict(list)
        for item in filtered_items:
            groups[item.resource_type].append(CloudResourceRead.model_validate(item))

        service_groups = [
            ServiceGroup(
                resource_type=rt,
                count=len(res_list),
                resources=res_list,
            )
            for rt, res_list in sorted(groups.items())
        ]

        return GroupedInventoryResponse(
            total=len(filtered_items),
            services=service_groups,
            hidden_default_count=hidden_default_count,
        )


    # ==================================================================
    # Internal helpers
    # ==================================================================
    async def _get_verified_account(
        self,
        user_id: int,
        account_id: int,
    ) -> AWSAccount:
        account = await self.aws_accounts_repo.get_by_id_for_user(
            account_id, user_id,
        )
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found",
            )
        return account

    @staticmethod
    def _resource_to_row(
        account: AWSAccount,
        res: InventoryResource,
        now: datetime,
    ) -> dict:
        """Map a collected InventoryResource to a CloudResource row dict.

        Classification metadata (resource_category, billable, is_default, is_aws_managed)
        is injected here from the schema lookup tables and collector extra metadata.
        """
        rtype = res.resource_type.value
        # Pull ARN from extra if the collector provided it, else fall back to
        # the top-level arn field on the schema (if set).
        arn = res.extra.pop("arn", None) or res.arn
        # Build metadata dict: start with collector-provided extra, then inject
        # classification fields (setdefault = collector values take precedence).
        metadata: Dict[str, Any] = dict(res.extra)
        metadata.setdefault(
            "resource_category",
            RESOURCE_TYPE_CATEGORY_MAP.get(rtype, "other"),
        )
        metadata.setdefault(
            "billable",
            RESOURCE_TYPE_BILLABLE_MAP.get(rtype, True),
        )
        is_default = bool(metadata.get("is_default", False))
        metadata["is_default"] = is_default
        metadata.setdefault("is_aws_managed", is_default)

        return {
            "aws_account_db_id": account.id,
            "aws_account_id": account.aws_account_id,
            "resource_id": res.resource_id,
            "resource_type": rtype,
            "service": _service_from_resource_type(rtype),
            "region": res.region,
            "name": res.name,
            "status": res.status,
            "arn": arn,
            "tags": res.tags,
            "resource_metadata": metadata,
            "discovered_at": now,
        }
