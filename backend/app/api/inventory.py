"""
Inventory API endpoints.

POST /inventory/sync           – collect from AWS, persist, return summary
POST /inventory/sync/trigger   – queue a background sync (manual trigger)
GET  /inventory                – return all persisted resources grouped by service
GET  /inventory/sync/status    – scheduler health / job list
"""

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.core.scheduler import get_scheduler_status, trigger_manual_sync
from app.schemas.inventory import (
    GroupedInventoryResponse,
    InventorySyncRequest,
    InventorySyncResponse,
)
from app.services.inventory_service import InventoryService

router = APIRouter(
    prefix="/inventory",
    tags=["Inventory"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_inventory_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> InventoryService:
    return InventoryService(session)


# ------------------------------------------------------------------
# Schemas local to this router
# ------------------------------------------------------------------
class ManualSyncRequest(BaseModel):
    account_id: Optional[int] = Field(
        default=None,
        ge=1,
        description="Sync a single account (omit to sync all)",
    )


class ManualSyncTriggerResponse(BaseModel):
    job_id: str
    message: str


class SchedulerStatusResponse(BaseModel):
    running: bool
    job_count: int
    jobs: list


# ------------------------------------------------------------------
# POST /inventory/sync  (foreground, returns summary)
# ------------------------------------------------------------------
@router.post(
    "/sync",
    response_model=InventorySyncResponse,
    status_code=status.HTTP_200_OK,
    summary="Sync inventory (foreground)",
    description=(
        "Collect resources from a connected AWS account, "
        "save them to the database, prune stale entries, "
        "and return a sync summary."
    ),
)
async def sync_inventory(
    body: InventorySyncRequest,
    current_user: ActiveUserDep,
    service: Annotated[InventoryService, Depends(_get_inventory_service)],
) -> InventorySyncResponse:
    """
    Trigger an inventory sync for the specified AWS account.

    The sync:
    1. Runs all (or selected) resource collectors against the account.
    2. Upserts every discovered resource into the database.
    3. Deletes stale resources that were not seen during this scan.
    4. Returns a summary with created / updated / deleted counts.
    """
    return await service.sync_inventory(
        user=current_user,
        account_id=body.account_id,
        resource_types=body.resource_types,
        region_override=body.region,
    )


# ------------------------------------------------------------------
# POST /inventory/sync/trigger  (background, returns immediately)
# ------------------------------------------------------------------
@router.post(
    "/sync/trigger",
    response_model=ManualSyncTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger background sync",
    description=(
        "Queue an immediate background inventory sync.  "
        "Returns 202 with the job ID; the sync runs asynchronously."
    ),
)
async def trigger_sync(
    body: ManualSyncRequest,
    current_user: ActiveUserDep,
) -> ManualSyncTriggerResponse:
    """
    Manually trigger a background inventory sync.

    * Omit ``account_id`` to sync **all** active accounts.
    * Duplicate triggers for the same scope are de-duplicated.
    """
    job_id = await trigger_manual_sync(account_db_id=body.account_id)
    scope = f"account {body.account_id}" if body.account_id else "all accounts"
    return ManualSyncTriggerResponse(
        job_id=job_id,
        message=f"Background sync queued for {scope}",
    )


# ------------------------------------------------------------------
# GET /inventory/sync/status
# ------------------------------------------------------------------
@router.get(
    "/sync/status",
    response_model=SchedulerStatusResponse,
    summary="Scheduler status",
    description="Return the current state of the background sync scheduler.",
)
async def scheduler_status(
    current_user: ActiveUserDep,
) -> SchedulerStatusResponse:
    info = get_scheduler_status()
    return SchedulerStatusResponse(**info)


# ------------------------------------------------------------------
# GET /inventory
# ------------------------------------------------------------------
@router.get(
    "",
    response_model=GroupedInventoryResponse,
    summary="Get inventory",
    description=(
        "Return all discovered resources across the authenticated "
        "user's AWS accounts, grouped by service type."
    ),
)
async def get_inventory(
    current_user: ActiveUserDep,
    service: Annotated[InventoryService, Depends(_get_inventory_service)],
    resource_type: Annotated[
        Optional[str],
        Query(
            description="Filter to a single resource type string (e.g. 'ec2:instance', 's3:bucket')"
        ),
    ] = None,
    scope: Annotated[
        Optional[str],
        Query(
            description=(
                "Resource scope: 'user' (User Resources), 'default' (Default Resources), "
                "or 'all' (All Resources). Defaults to 'user'."
            ),
        ),
    ] = None,
    include_default: Annotated[
        Optional[bool],
        Query(description="Legacy boolean flag: if true, equivalent to scope='all'."),
    ] = None,
) -> GroupedInventoryResponse:
    """
    Return persisted inventory items for every active AWS account
    that belongs to the current user, grouped by ``resource_type``.
    """
    resolved_scope = "user"
    if scope in ("user", "default", "all"):
        resolved_scope = scope
    elif include_default is True:
        resolved_scope = "all"

    return await service.get_grouped_inventory(
        user=current_user,
        resource_type=resource_type,
        scope=resolved_scope,
    )
