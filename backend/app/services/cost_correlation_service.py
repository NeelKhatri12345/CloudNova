"""
CostCorrelationService — join inventory resources with synced Cost Explorer data.

Correlation is performed at **service + region + account** granularity using
``CostRecord`` rows (SERVICE×REGION daily sync).  When billable resources exist
in a matching bucket, the pool total is split equally among them.

Important
---------
* This service **never** claims resource-level Cost Explorer data unless AWS
  exposes that dimension (not available in the default sync path).
* Resources without matching cost receive ``cost=null`` (not zero).
* Unmatched CE cost and unmatched resources are returned explicitly.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import DefaultDict, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.cost_record_repository import CostRecordRepository
from app.repositories.inventory_repository import CloudResourceRepository
from app.schemas.cost_correlation import (
    CorrelatedResourceCost,
    CostAttributionLevel,
    CostCorrelationResponse,
    CostCorrelationSummary,
    UnmatchedCostEntry,
    UnmatchedResourceEntry,
)
from app.schemas.inventory import RESOURCE_TYPE_BILLABLE_MAP
from app.services.cost_correlation_mapper import (
    GLOBAL_INVENTORY_SERVICES,
    correlation_bucket_key,
    cost_bucket_key,
    map_ce_service_to_inventory,
)

logger = get_logger(__name__)

_ZERO = Decimal("0")
_ALLOCATION_QUANT = Decimal("0.0001")


class _CostPool:
    __slots__ = ("total", "currency", "ce_service_names")

    def __init__(self) -> None:
        self.total = _ZERO
        self.currency = "USD"
        self.ce_service_names: Set[str] = set()


class CostCorrelationService:
    """Correlate persisted inventory resources with synced CE cost records."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.cost_repo = CostRecordRepository(session)
        self.inventory_repo = CloudResourceRepository(session)

    async def get_correlation(
        self,
        user_id: int,
        account_id: int,
        start_date: date,
        end_date: date,
    ) -> CostCorrelationResponse:
        """Build a correlated resource-cost report for one account and window."""
        account = await self.accounts_repo.get_by_id_for_user(account_id, user_id)
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )

        cost_rows = await self.cost_repo.list_all_by_date_range(
            account.id,
            start_date,
            end_date,
        )
        resources = await self.inventory_repo.list_by_account(account.id)

        pools, unmatched_costs, currency = self._build_cost_pools(cost_rows)
        billable_by_bucket = self._group_billable_resources(resources)

        correlated: List[CorrelatedResourceCost] = []
        unmatched_resources: List[UnmatchedResourceEntry] = []
        allocated_total = _ZERO
        resources_with_cost = 0
        resources_without_cost = 0

        for resource in resources:
            meta = resource.resource_metadata or {}
            if meta.get("is_default") or meta.get("is_aws_managed"):
                continue

            key = correlation_bucket_key(resource.service, resource.region)
            billable = self._is_billable(resource.resource_type, meta)

            if not billable:
                correlated.append(
                    self._resource_entry(
                        account,
                        resource,
                        cost=None,
                        currency=None,
                        attribution=CostAttributionLevel.NONE,
                    )
                )
                unmatched_resources.append(
                    UnmatchedResourceEntry(
                        account_id=account.id,
                        aws_account_id=account.aws_account_id,
                        resource_id=resource.resource_id,
                        resource_type=resource.resource_type,
                        service=resource.service,
                        region=resource.region,
                        status=resource.status,
                        reason="non_billable",
                    )
                )
                resources_without_cost += 1
                continue

            pool = pools.get(key)
            peers = billable_by_bucket.get(key, [])

            # Fall back to global cost pool for global services (e.g. S3 global CE cost)
            if (
                pool is None or pool.total <= _ZERO
            ) and resource.service in GLOBAL_INVENTORY_SERVICES:
                global_key = (resource.service, "global")
                global_pool = pools.get(global_key)
                if global_pool is not None and global_pool.total > _ZERO:
                    pool = global_pool
                    peers = billable_by_bucket.get(global_key, [])
                    key = global_key

            if pool is None or pool.total <= _ZERO or not peers:
                correlated.append(
                    self._resource_entry(
                        account,
                        resource,
                        cost=None,
                        currency=None,
                        attribution=CostAttributionLevel.NONE,
                    )
                )
                unmatched_resources.append(
                    UnmatchedResourceEntry(
                        account_id=account.id,
                        aws_account_id=account.aws_account_id,
                        resource_id=resource.resource_id,
                        resource_type=resource.resource_type,
                        service=resource.service,
                        region=resource.region,
                        status=resource.status,
                        reason="no_cost_data",
                    )
                )
                resources_without_cost += 1
                continue

            share = self._allocate_share(pool.total, len(peers))
            correlated.append(
                self._resource_entry(
                    account,
                    resource,
                    cost=share,
                    currency=pool.currency,
                    attribution=CostAttributionLevel.SERVICE_REGION_ALLOCATED,
                    pool_service=key[0],
                    pool_region=key[1],
                    pool_total=pool.total,
                    resources_in_pool=len(peers),
                )
            )
            allocated_total += share
            resources_with_cost += 1

        # Mark pools consumed by at least one billable resource as matched.
        matched_buckets = {
            key for key, peers in billable_by_bucket.items() if peers and pools.get(key)
        }
        for key, pool in pools.items():
            if key in matched_buckets:
                continue
            inv_service, inv_region = key
            ce_names = ", ".join(sorted(pool.ce_service_names))
            unmatched_costs.append(
                UnmatchedCostEntry(
                    ce_service_name=ce_names,
                    inventory_service=inv_service,
                    region=inv_region,
                    cost=pool.total,
                    currency=pool.currency,
                    reason="no_matching_resources",
                )
            )

        total_cost = sum((p.total for p in pools.values()), _ZERO)
        unattributed = total_cost - allocated_total
        if unattributed < _ZERO:
            unattributed = _ZERO

        summary = CostCorrelationSummary(
            total_cost=total_cost,
            allocated_cost=allocated_total,
            unattributed_cost=unattributed,
            resource_count=len(correlated),
            resources_with_cost=resources_with_cost,
            resources_without_cost=resources_without_cost,
            unmatched_cost_entries=len(unmatched_costs),
            unmatched_resource_entries=len(unmatched_resources),
        )

        logger.info(
            "[cost-correlation] account=%s window=%s→%s resources=%d allocated=%s unattributed=%s",
            account.aws_account_id,
            start_date,
            end_date,
            len(correlated),
            allocated_total,
            unattributed,
        )

        return CostCorrelationResponse(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            start_date=start_date,
            end_date=end_date,
            currency=currency,
            resources=correlated,
            unmatched_costs=unmatched_costs,
            unmatched_resources=unmatched_resources,
            summary=summary,
        )

    # ==================================================================
    # Internal helpers
    # ==================================================================

    @staticmethod
    def _build_cost_pools(
        cost_rows,
    ) -> Tuple[Dict[Tuple[str, str], _CostPool], List[UnmatchedCostEntry], str]:
        pools: Dict[Tuple[str, str], _CostPool] = {}
        unmatched: List[UnmatchedCostEntry] = []
        currency = "USD"

        for row in cost_rows:
            currency = row.currency or currency
            inv_service = map_ce_service_to_inventory(row.service_name)
            amount = Decimal(str(row.amount))

            if inv_service is None:
                unmatched.append(
                    UnmatchedCostEntry(
                        ce_service_name=row.service_name,
                        inventory_service=None,
                        region=row.region,
                        cost=amount,
                        currency=row.currency or currency,
                        reason="unmapped_service",
                    )
                )
                continue

            key = cost_bucket_key(inv_service, row.region)
            pool = pools.setdefault(key, _CostPool())
            pool.total += amount
            pool.currency = row.currency or currency
            pool.ce_service_names.add(row.service_name)

        return pools, unmatched, currency

    @staticmethod
    def _group_billable_resources(resources) -> DefaultDict[Tuple[str, str], List]:
        buckets: DefaultDict[Tuple[str, str], List] = defaultdict(list)
        for resource in resources:
            meta = resource.resource_metadata or {}
            if meta.get("is_default") or meta.get("is_aws_managed"):
                continue
            if not CostCorrelationService._is_billable(resource.resource_type, meta):
                continue
            key = correlation_bucket_key(resource.service, resource.region)
            buckets[key].append(resource)
            if resource.service in GLOBAL_INVENTORY_SERVICES and key[1] != "global":
                buckets[(resource.service, "global")].append(resource)
        return buckets

    @staticmethod
    def _is_billable(resource_type: str, metadata: dict) -> bool:
        if "billable" in metadata:
            return bool(metadata["billable"])
        return RESOURCE_TYPE_BILLABLE_MAP.get(resource_type, False)

    @staticmethod
    def _allocate_share(pool_total: Decimal, resource_count: int) -> Decimal:
        if resource_count <= 0:
            return _ZERO
        share = pool_total / Decimal(resource_count)
        return share.quantize(_ALLOCATION_QUANT, rounding=ROUND_HALF_UP)

    @staticmethod
    def _resource_entry(
        account,
        resource,
        *,
        cost: Optional[Decimal],
        currency: Optional[str],
        attribution: CostAttributionLevel,
        pool_service: Optional[str] = None,
        pool_region: Optional[str] = None,
        pool_total: Optional[Decimal] = None,
        resources_in_pool: Optional[int] = None,
    ) -> CorrelatedResourceCost:
        return CorrelatedResourceCost(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            resource_id=resource.resource_id,
            resource_type=resource.resource_type,
            service=resource.service,
            region=resource.region,
            status=resource.status,
            cost=cost,
            currency=currency,
            attribution=attribution,
            pool_service=pool_service,
            pool_region=pool_region,
            pool_total=pool_total,
            resources_in_pool=resources_in_pool,
        )
