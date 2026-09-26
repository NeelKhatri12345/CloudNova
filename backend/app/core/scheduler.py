"""
Background inventory sync scheduler (APScheduler).

Responsibilities
----------------
* Run an interval job that syncs every active AWS account.
* Retry individual account syncs on failure (configurable).
* Prevent duplicate job execution via APScheduler's ``replace_existing``.
* Expose helpers so the API layer can trigger a manual sync.
* Log every lifecycle event: start, success, failure, retry, skip.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, JobEvent
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.integrations.aws import AWSClientFactory, AWSSessionManager
from app.integrations.aws.collectors import ALL_COLLECTORS
from app.models.aws_account import AWSAccount
from app.repositories.inventory_repository import CloudResourceRepository

logger = get_logger("scheduler")

# ---------------------------------------------------------------------------
# Module-level scheduler singleton
# ---------------------------------------------------------------------------
_scheduler: Optional[AsyncIOScheduler] = None

JOB_ID_PREFIX = "inventory_sync"
SCHEDULED_JOB_ID = f"{JOB_ID_PREFIX}_interval"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_scheduler() -> AsyncIOScheduler:
    """Return the module-level scheduler, creating it if needed."""
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler(
            job_defaults={
                "coalesce": True,  # merge missed runs
                "max_instances": 1,  # never run two syncs in parallel
                "misfire_grace_time": 300,  # 5 min grace for misfires
            },
        )
    return _scheduler


async def start_scheduler() -> None:
    """Start the scheduler and register the interval job (idempotent)."""
    settings = get_settings()
    if not settings.INVENTORY_SYNC_ENABLED:
        logger.info("Inventory background sync is DISABLED by config")
        return

    scheduler = get_scheduler()

    # Listener for logging
    scheduler.add_listener(_on_job_event, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)

    # Register (or replace) the interval job — prevents duplicates
    scheduler.add_job(
        _sync_all_accounts,
        trigger=IntervalTrigger(minutes=settings.INVENTORY_SYNC_INTERVAL_MINUTES),
        id=SCHEDULED_JOB_ID,
        name="Inventory periodic sync (all accounts)",
        replace_existing=True,
    )

    if not scheduler.running:
        scheduler.start()
        logger.info(
            "Scheduler started — inventory sync every %d min",
            settings.INVENTORY_SYNC_INTERVAL_MINUTES,
        )


async def stop_scheduler() -> None:
    """Gracefully shut down the scheduler."""
    scheduler = get_scheduler()
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler shut down")


async def trigger_manual_sync(account_db_id: Optional[int] = None) -> str:
    """
    Queue an immediate one-shot sync.

    Args:
        account_db_id: If given, sync only that account; otherwise all.

    Returns:
        The APScheduler job ID for the queued run.
    """
    scheduler = get_scheduler()
    if not scheduler.running:
        # Auto-start if the scheduler was disabled but a manual trigger arrives
        scheduler.start()
        logger.info("Scheduler auto-started for manual trigger")

    job_id = (
        f"{JOB_ID_PREFIX}_manual_{account_db_id}"
        if account_db_id
        else f"{JOB_ID_PREFIX}_manual_all"
    )

    # Prevent duplicate manual triggers for the same scope
    existing = scheduler.get_job(job_id)
    if existing is not None:
        logger.warning("Manual sync job %s already queued — skipping", job_id)
        return job_id

    if account_db_id:
        scheduler.add_job(
            _sync_single_account,
            args=[account_db_id],
            id=job_id,
            name=f"Manual sync account {account_db_id}",
            replace_existing=True,
        )
    else:
        scheduler.add_job(
            _sync_all_accounts,
            id=job_id,
            name="Manual sync all accounts",
            replace_existing=True,
        )

    logger.info("Queued manual sync job %s", job_id)
    return job_id


def get_scheduler_status() -> dict:
    """Return a snapshot of the scheduler state for health/debug endpoints."""
    scheduler = get_scheduler()
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append(
            {
                "id": job.id,
                "name": job.name,
                "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
                "trigger": str(job.trigger),
            }
        )
    return {
        "running": scheduler.running,
        "job_count": len(jobs),
        "jobs": jobs,
    }


# ---------------------------------------------------------------------------
# Job implementations
# ---------------------------------------------------------------------------


async def _sync_all_accounts() -> None:
    """Iterate over every active AWS account and sync each one."""
    logger.info("Starting scheduled inventory sync for ALL accounts")
    async with AsyncSessionLocal() as session:
        account_ids = await _get_all_active_account_ids(session)

    if not account_ids:
        logger.info("No active AWS accounts found — nothing to sync")
        return

    logger.info("Found %d active account(s) to sync", len(account_ids))
    succeeded, failed = 0, 0
    for acct_id in account_ids:
        ok = await _sync_single_account(acct_id)
        if ok:
            succeeded += 1
        else:
            failed += 1

    logger.info(
        "Scheduled sync complete: %d succeeded, %d failed out of %d",
        succeeded,
        failed,
        len(account_ids),
    )


async def _sync_single_account(account_db_id: int) -> bool:
    """
    Sync one account with retry logic.

    Returns True on success, False if all retries exhausted.
    """
    settings = get_settings()
    max_retries = settings.INVENTORY_SYNC_MAX_RETRIES
    retry_delay = settings.INVENTORY_SYNC_RETRY_DELAY_SECONDS

    for attempt in range(1, max_retries + 2):  # attempt 1 .. max_retries+1
        try:
            async with AsyncSessionLocal() as session:
                account = await session.get(AWSAccount, account_db_id)
                if account is None or not account.is_active:
                    logger.warning(
                        "Account %d not found or inactive — skipping",
                        account_db_id,
                    )
                    return True  # not a failure, just nothing to do

                logger.info(
                    "Syncing account %s (db_id=%d) attempt %d/%d",
                    account.aws_account_id,
                    account_db_id,
                    attempt,
                    max_retries + 1,
                )

                await _run_sync_for_account(session, account)

            logger.info(
                "Sync succeeded for account %s (db_id=%d)",
                account.aws_account_id,
                account_db_id,
            )
            return True

        except Exception as exc:
            logger.error(
                "Sync failed for account db_id=%d (attempt %d/%d): %s",
                account_db_id,
                attempt,
                max_retries + 1,
                exc,
                exc_info=True,
            )
            if attempt <= max_retries:
                logger.info(
                    "Retrying account db_id=%d in %d seconds ...",
                    account_db_id,
                    retry_delay,
                )
                await asyncio.sleep(retry_delay)
            else:
                logger.error(
                    "All %d retries exhausted for account db_id=%d",
                    max_retries + 1,
                    account_db_id,
                )
    return False


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


async def _get_all_active_account_ids(session: AsyncSession) -> list[int]:
    stmt = select(AWSAccount.id).where(AWSAccount.is_active.is_(True))
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def _run_sync_for_account(
    session: AsyncSession,
    account: AWSAccount,
) -> None:
    """Run multi-region collectors + upsert + prune for a single account."""
    from collections import defaultdict

    from app.services.inventory_collector_runner import collect_account_inventory
    from app.services.inventory_service import InventoryService

    session_manager = AWSSessionManager()
    client_factory = AWSClientFactory(session_manager)
    cloud_resource_repo = CloudResourceRepository(session)

    result = collect_account_inventory(
        account,
        client_factory=client_factory,
        session_manager=session_manager,
    )

    now = datetime.now(timezone.utc)
    seen_ids_by_type: dict[str, list[str]] = defaultdict(list)
    rows_to_upsert = []

    for res in result.resources:
        rtype = res.resource_type.value
        seen_ids_by_type[rtype].append(res.resource_id)
        row = InventoryService._resource_to_row(account, res, now)
        rows_to_upsert.append(row)

    if rows_to_upsert:
        await cloud_resource_repo.bulk_upsert_raw(rows_to_upsert)

    if result.errors:
        logger.warning(
            "Background inventory sync for %s completed with %d collector error(s): %s",
            account.aws_account_id,
            len(result.errors),
            "; ".join(result.errors[:5]),
        )

    # Prune stale rows safely
    from app.integrations.aws.collectors import GLOBAL_COLLECTORS

    global_types = {cls.resource_type.value for cls in GLOBAL_COLLECTORS}

    total_deleted = 0
    for rtype in [c.resource_type.value for c in ALL_COLLECTORS]:
        if rtype in global_types:
            regions_to_prune = None
        else:
            regions_to_prune = result.successful_regions_by_type.get(rtype, [])
            if not regions_to_prune:
                # If we didn't successfully scan any regions for this regional type, do not prune
                continue

        deleted = await cloud_resource_repo.delete_stale(
            account.id,
            rtype,
            seen_ids_by_type.get(rtype, []),
            regions=regions_to_prune,
            auto_commit=False,
        )
        total_deleted += deleted

    await session.commit()

    logger.info(
        "Account %s sync done: %d upserted across %d region(s), %d stale deleted",
        account.aws_account_id,
        len(rows_to_upsert),
        len(result.regions_scanned),
        total_deleted,
    )


# ---------------------------------------------------------------------------
# APScheduler event listener
# ---------------------------------------------------------------------------


def _on_job_event(event: JobEvent) -> None:
    if event.code == EVENT_JOB_EXECUTED:
        logger.debug("Job %s executed successfully", event.job_id)
    elif event.code == EVENT_JOB_ERROR:
        logger.error(
            "Job %s raised an exception: %s",
            event.job_id,
            event.exception,
            exc_info=event.traceback,
        )
