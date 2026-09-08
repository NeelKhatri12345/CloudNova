"""
Database enum types.
"""
import enum


class RecommendationStatus(str, enum.Enum):
    """Lifecycle status for a cost recommendation."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    IMPLEMENTED = "implemented"
    DISMISSED = "dismissed"


class CostGranularity(str, enum.Enum):
    """Billing aggregation period for a cost record."""

    DAILY = "daily"
    MONTHLY = "monthly"


class ApprovalStatus(str, enum.Enum):
    """Lifecycle status for a human approval request."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTING = "executing"
    EXECUTED = "executed"
    FAILED = "failed"


class AuditAction(str, enum.Enum):
    """Actions recorded in the audit log."""

    REQUEST_APPROVAL = "request_approval"
    APPROVE = "approve"
    REJECT = "reject"
    EXECUTE_START = "execute_start"
    EXECUTE_SUCCESS = "execute_success"
    EXECUTE_FAILURE = "execute_failure"

