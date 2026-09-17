"""
IaC remediation run state machine (Phase 3B-1 foundation).

Transitions are service-controlled; arbitrary status changes are rejected.
"""
from __future__ import annotations

from typing import FrozenSet, Mapping

from app.models.enums import IacRemediationRunStatus

TERMINAL_IAC_REMEDIATION_STATUSES: FrozenSet[IacRemediationRunStatus] = frozenset(
    {
        IacRemediationRunStatus.PLAN_FAILED,
        IacRemediationRunStatus.APPLIED,
        IacRemediationRunStatus.FAILED,
    }
)

_VALID_TRANSITIONS: Mapping[IacRemediationRunStatus, FrozenSet[IacRemediationRunStatus]] = {
    IacRemediationRunStatus.GENERATING: frozenset(
        {IacRemediationRunStatus.PR_CREATED, IacRemediationRunStatus.FAILED},
    ),
    IacRemediationRunStatus.PR_CREATED: frozenset(
        {IacRemediationRunStatus.PLAN_RUNNING, IacRemediationRunStatus.FAILED},
    ),
    IacRemediationRunStatus.PLAN_RUNNING: frozenset(
        {
            IacRemediationRunStatus.PLAN_PASSED,
            IacRemediationRunStatus.PLAN_FAILED,
            IacRemediationRunStatus.FAILED,
        },
    ),
    IacRemediationRunStatus.PLAN_PASSED: frozenset(
        {
            IacRemediationRunStatus.AWAITING_MERGE,
            IacRemediationRunStatus.APPLYING,
            IacRemediationRunStatus.FAILED,
        },
    ),
    IacRemediationRunStatus.AWAITING_MERGE: frozenset(
        {IacRemediationRunStatus.APPLYING, IacRemediationRunStatus.FAILED},
    ),
    IacRemediationRunStatus.APPLYING: frozenset(
        {IacRemediationRunStatus.APPLIED, IacRemediationRunStatus.FAILED},
    ),
    IacRemediationRunStatus.PLAN_FAILED: frozenset(),
    IacRemediationRunStatus.APPLIED: frozenset(),
    IacRemediationRunStatus.FAILED: frozenset(),
}


def assert_iac_remediation_transition(
    current: IacRemediationRunStatus,
    target: IacRemediationRunStatus,
) -> None:
    allowed = _VALID_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ValueError(
            f"Cannot transition IaC remediation run from '{current.value}' to '{target.value}'."
        )


def is_active_iac_remediation_status(status: IacRemediationRunStatus) -> bool:
    return status not in TERMINAL_IAC_REMEDIATION_STATUSES
