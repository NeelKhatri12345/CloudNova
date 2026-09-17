"""IaC remediation state machine tests."""
import pytest

from app.models.enums import IacRemediationRunStatus
from app.services.iac_remediation_state_machine import (
    assert_iac_remediation_transition,
    is_active_iac_remediation_status,
)


def test_generating_to_pr_created():
    assert_iac_remediation_transition(
        IacRemediationRunStatus.GENERATING,
        IacRemediationRunStatus.PR_CREATED,
    )


def test_terminal_cannot_transition():
    with pytest.raises(ValueError):
        assert_iac_remediation_transition(
            IacRemediationRunStatus.APPLIED,
            IacRemediationRunStatus.GENERATING,
        )


def test_invalid_transition():
    with pytest.raises(ValueError):
        assert_iac_remediation_transition(
            IacRemediationRunStatus.GENERATING,
            IacRemediationRunStatus.PLAN_PASSED,
        )


def test_active_vs_terminal():
    assert is_active_iac_remediation_status(IacRemediationRunStatus.GENERATING)
    assert not is_active_iac_remediation_status(IacRemediationRunStatus.FAILED)
