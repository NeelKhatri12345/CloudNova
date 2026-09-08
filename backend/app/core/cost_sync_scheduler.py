"""
Background cost sync scheduler.

Responsibilities
----------------
* Register a periodic job that syncs AWS Cost Explorer data for every active
  account on a configurable interval.
* Track per-account sync state in memory:
    - current status  (PENDING / RUNNING / SUCCESS / FAILED)
    - last sync timestamp (when the sync *started*)
    - last success timestamp
    - last error message
    - running counters (sync_count, fail_count, consecutive_failures)
* Retry individual account syncs on failure with configurable delay.
* Prevent duplicate jobs via ``replace_existing=True``.
* Emit structured log entries at every lifecycle stage.

Design notes
------------
* Uses its own ``AsyncIOScheduler`` instance (separate from the inventory
  scheduler) so cost and inventory syncs can be tuned independently.
* Bypasses ``CostSyncService`` user-ownership checks by working directly with
  the ``AWSAccount`` ORM object — the same pattern used by the inventory
  background scheduler.
* Does NOT import or modify the inventory scheduler module.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Dict, List, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSSessionConfig,
    AWSSessionManager,
)
from app.integrations.aws.collectors.cost_explorer import CostExplorerCollector
from app.models.aws_account import AWSAccount
from app.models.enums import CostGranularity
from app.repositories.cost_record_repository import CostRecordRepository
from app.schemas.cost_explorer import CostMetric

logger = get_logger("cost_sync_scheduler")

# ---------------------------------------------------------------------------
# Job ID constants
# ---------------------------------------------------------------------------

COST_SYNC_JOB_ID = "cost_sync_interval"
COST_SYNC_JOB_PREFIX = "cost_sync"

# ---------------------------------------------------------------------------
# Per-account sync state
# ---------------------------------------------------------------------------


class CostSyncStatus(str, Enum):
    """Lifecycle states for a single account's cost sync."""

    PENDING = "pending"    # registered but not yet run
    RUNNING = "running"    # sync in progress
    SUCCESS = "success"    # last sync completed without error
    FAILED = "failed"      # last sync ended with an error (may be retrying)


@dataclass
class CostSyncState:
    """In-memory record of one account's cost sync history.

    Reset to ``PENDING`` when the scheduler module is restarted
    (i.e., when the process restarts).  For persistent tracking
    across restarts, extend this with a database table.
    """

    account_db_id: int
    aws_account_id: str
    status: CostSyncStatus = CostSyncStatus.PENDING

    # Timestamps
    last_sync_at: Optional[datetime] = None       # when the last sync *started*
    last_success_at: Optional[datetime] = None    # when the last sync *succeeded*

    # Error info
    last_error: Optional[str] = None

    # Counters
    sync_count: int = 0             # total successful syncs
    fail_count: int = 0             # total failed attempts (all time)
    consecutive_failures: int = 0  # resets to 0 on each success


# In-memory store: account_db_id → CostSyncState
_SYNC_STATE: Dict[int, CostSyncState] = {}

# ---------------------------------------------------------------------------
# Module-level scheduler singleton
# ---------------------------------------------------------------------------

_cost_scheduler: Optional[AsyncIOScheduler] = None


def get_cost_scheduler() -> AsyncIOScheduler:
    """Return (or create) the module-level cost sync scheduler."""
    global _cost_scheduler
    if _cost_scheduler is None:
        _cost_scheduler = AsyncIOScheduler(
            job_defaults={
                "coalesce": True,           # merge missed runs
                "max_instances": 1,         # no parallel executions of the same job
                "misfire_grace_time": 600,  # 10-minute grace window for misfires
            }
        )
    return _cost_scheduler


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_sync_state(account_db_id: int) -> Optional[CostSyncState]:
    """Return the current sync state for *account_db_id*, or ``None``."""
    return _SYNC_STATE.get(account_db_id)


def get_all_sync_states() -> Dict[int, CostSyncState]:
    """Return a shallow copy of the entire per-account state map."""
    return dict(_SYNC_STATE)


async def start_cost_sync_scheduler() -> None:
    """Start the scheduler and register the periodic cost sync job (idempotent).

    If ``COST_SYNC_ENABLED`` is ``False`` the function is a no-op.
    """
    settings = get_settings()
    if not settings.COST_SYNC_ENABLED:
        logger.info("[cost-scheduler] Background cost sync is DISABLED by config")
        return

    scheduler = get_cost_scheduler()

    scheduler.add_job(
        _sync_all_accounts_cost,
        trigger=IntervalTrigger(minutes=settings.COST_SYNC_INTERVAL_MINUTES),
        id=COST_SYNC_JOB_ID,
        name="Cost periodic sync (all accounts)",
        replace_existing=True,
    )

    if not scheduler.running:
        scheduler.start()
        logger.info(
            "[cost-scheduler] Scheduler started — cost sync every %d min",
            settings.COST_SYNC_INTERVAL_MINUTES,
        )


async def stop_cost_sync_scheduler() -> None:
    """Gracefully shut down the cost sync scheduler (no-op if not running)."""
    scheduler = get_cost_scheduler()
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("[cost-scheduler] Scheduler shut down")


async def trigger_cost_sync_for_account(account_db_id: int) -> str:
    """Queue an immediate one-shot cost sync for *account_db_id*.

    Returns the APScheduler job ID.  Duplicate triggers for the same account
    are de-duplicated (existing job is kept, a warning is emitted).
    """
    scheduler = get_cost_scheduler()
    if not scheduler.running:
        scheduler.start()
        logger.info("[cost-scheduler] Scheduler auto-started for manual trigger")

    job_id = f"{COST_SYNC_JOB_PREFIX}_manual_{account_db_id}"
    if scheduler.get_job(job_id) is not None:
        logger.warning(
            "[cost-scheduler] Manual sync job %s already queued — skipping",
            job_id,
        )
        return job_id

    scheduler.add_job(
        _sync_single_account_cost,
        args=[account_db_id],
        id=job_id,
        name=f"Manual cost sync account {account_db_id}",
        replace_existing=True,
    )
    logger.info("[cost-scheduler] Queued manual cost sync job %s", job_id)
    return job_id


def get_cost_sync_scheduler_status() -> dict:
    """Return a snapshot of the scheduler state and per-account sync statuses.

    Suitable for health-check or debug API responses.
    """
    scheduler = get_cost_scheduler()
    jobs = [
        {
            "id": job.id,
            "name": job.name,
            "next_run": (
                job.next_run_time.isoformat() if job.next_run_time else None
            ),
            "trigger": str(job.trigger),
        }
        for job in scheduler.get_jobs()
    ]
    sync_states = {
        acct_id: {
            "aws_account_id": state.aws_account_id,
            "status": state.status.value,
            "last_sync_at": (
                state.last_sync_at.isoformat() if state.last_sync_at else None
            ),
            "last_success_at": (
                state.last_success_at.isoformat()
                if state.last_success_at
                else None
            ),
            "last_error": state.last_error,
            "sync_count": state.sync_count,
            "fail_count": state.fail_count,
            "consecutive_failures": state.consecutive_failures,
        }
        for acct_id, state in _SYNC_STATE.items()
    }
    return {
        "running": scheduler.running,
        "job_count": len(jobs),
        "jobs": jobs,
        "account_sync_states": sync_states,
    }


# ---------------------------------------------------------------------------
# Job implementations
# ---------------------------------------------------------------------------


async def _sync_all_accounts_cost() -> None:
    """Fetch every active account and run cost sync for each one."""
    logger.info("[cost-scheduler] Starting scheduled cost sync for ALL accounts")

    async with AsyncSessionLocal() as session:
        account_ids = await _get_all_active_account_ids(session)

    if not account_ids:
        logger.info("[cost-scheduler] No active accounts found — nothing to sync")
        return

    logger.info(
        "[cost-scheduler] Found %d active account(s) to sync", len(account_ids)
    )

    succeeded = failed = 0
    for account_db_id in account_ids:
        ok = await _sync_single_account_cost(account_db_id)
        if ok:
            succeeded += 1
        else:
            failed += 1

    logger.info(
        "[cost-scheduler] Scheduled cost sync complete: "
        "%d succeeded, %d failed out of %d",
        succeeded,
        failed,
        len(account_ids),
    )


async def _sync_single_account_cost(account_db_id: int) -> bool:
    """Sync cost data for one account, retrying on transient failures.

    Returns ``True`` on success (or if the account was inactive / missing),
    ``False`` if all retries were exhausted.

    State transitions::

        PENDING  →  RUNNING  →  SUCCESS   (on success)
        RUNNING  →  RUNNING  →  …         (while retrying)
        RUNNING  →  FAILED               (when retries exhausted)
    """
    settings = get_settings()
    max_retries = settings.COST_SYNC_MAX_RETRIES
    retry_delay = settings.COST_SYNC_RETRY_DELAY_SECONDS
    days = settings.COST_SYNC_DAYS_LOOKBACK

    for attempt in range(1, max_retries + 2):  # 1 .. max_retries + 1
        try:
            async with AsyncSessionLocal() as session:
                account: Optional[AWSAccount] = await session.get(
                    AWSAccount, account_db_id
                )
                if account is None or not account.is_active:
                    logger.warning(
                        "[cost-scheduler] Account db_id=%d not found or inactive"
                        " — skipping",
                        account_db_id,
                    )
                    return True  # not an error; nothing to do

                # ----- initialize / update state -----
                if account_db_id not in _SYNC_STATE:
                    _SYNC_STATE[account_db_id] = CostSyncState(
                        account_db_id=account_db_id,
                        aws_account_id=account.aws_account_id,
                    )
                state = _SYNC_STATE[account_db_id]
                state.status = CostSyncStatus.RUNNING
                state.last_sync_at = datetime.now(timezone.utc)

                logger.info(
                    "[cost-scheduler] Syncing account %s (db_id=%d) "
                    "attempt %d/%d",
                    account.aws_account_id,
                    account_db_id,
                    attempt,
                    max_retries + 1,
                )

                result = await _run_cost_sync_for_account(session, account, days)

            # ----- success -----
            state.status = CostSyncStatus.SUCCESS
            state.last_success_at = datetime.now(timezone.utc)
            state.sync_count += 1
            state.consecutive_failures = 0
            state.last_error = None

            logger.info(
                "[cost-scheduler] Cost sync succeeded for account %s (db_id=%d)"
                " | imported=%d updated=%d skipped=%d",
                account.aws_account_id,
                account_db_id,
                result.get("imported", 0),
                result.get("updated", 0),
                result.get("skipped", 0),
            )
            return True

        except Exception as exc:
            # Update state on this attempt's failure
            if account_db_id in _SYNC_STATE:
                _SYNC_STATE[account_db_id].fail_count += 1
                _SYNC_STATE[account_db_id].consecutive_failures += 1
                _SYNC_STATE[account_db_id].last_error = str(exc)

            logger.error(
                "[cost-scheduler] Cost sync failed for account db_id=%d "
                "(attempt %d/%d): %s",
                account_db_id,
                attempt,
                max_retries + 1,
                exc,
                exc_info=True,
            )

            if attempt <= max_retries:
                logger.info(
                    "[cost-scheduler] Retrying account db_id=%d in %d s …",
                    account_db_id,
                    retry_delay,
                )
                await asyncio.sleep(retry_delay)
            else:
                logger.error(
                    "[cost-scheduler] All %d retries exhausted for account"
                    " db_id=%d",
                    max_retries + 1,
                    account_db_id,
                )
                if account_db_id in _SYNC_STATE:
                    _SYNC_STATE[account_db_id].status = CostSyncStatus.FAILED

    return False


# ---------------------------------------------------------------------------
# Core sync logic (no user-ownership check — scheduler context)
# ---------------------------------------------------------------------------


async def _run_cost_sync_for_account(
    session: AsyncSession,
    account: AWSAccount,
    days: int,
) -> dict:
    """Collect cost data and upsert into ``cost_records``.

    Uses ``CostExplorerCollector`` + ``CostRecordRepository`` directly,
    bypassing ``CostSyncService`` (which requires a user-ownership check).

    Returns a dict with ``imported``, ``updated``, ``skipped`` counts.
    """
    today = datetime.now(timezone.utc).date()
    start_date: date = today - timedelta(days=days)
    end_date: date = today  # CE end is exclusive

    assume_cfg = AWSAssumeRoleConfig(
        role_arn=account.role_arn,
        role_session_name=f"CloudNova-CostScheduler-{account.aws_account_id}",
    )
    session_cfg = AWSSessionConfig(region_name="us-east-1")
    session_manager = AWSSessionManager()
    client_factory = AWSClientFactory(session_manager)

    collector = CostExplorerCollector(
        client_factory,
        assume_role_config=assume_cfg,
        session_config=session_cfg,
    )

    report = collector.collect(
        aws_account_id=account.aws_account_id,
        start_date=start_date,
        end_date=end_date,
        metric=CostMetric.UNBLENDED_COST,
    )

    rows = [
        {
            "aws_account_id": account.id,
            "service_name": rec.service,
            "usage_date": rec.usage_date,
            "region": rec.region,
            "amount": rec.amount,
            "currency": rec.currency,
            "granularity": CostGranularity.DAILY,
        }
        for rec in report.records
    ]

    cost_repo = CostRecordRepository(session)
    imported, updated, skipped = await cost_repo.batch_upsert(
        rows, CostGranularity.DAILY
    )
    await session.commit()

    logger.info(
        "[cost-scheduler] Account %s: %d records → imported=%d updated=%d skipped=%d",
        account.aws_account_id,
        len(rows),
        imported,
        updated,
        skipped,
    )
    return {"imported": imported, "updated": updated, "skipped": skipped}


# ---------------------------------------------------------------------------
# Database helper
# ---------------------------------------------------------------------------


async def _get_all_active_account_ids(session: AsyncSession) -> List[int]:
    """Return the DB primary keys of all active AWS accounts."""
    stmt = select(AWSAccount.id).where(AWSAccount.is_active.is_(True))
    result = await session.execute(stmt)
    return list(result.scalars().all())
