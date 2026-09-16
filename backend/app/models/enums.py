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


class SavingsMeasurementStatus(str, enum.Enum):
    """Lifecycle status for realized savings measurement."""

    AWAITING_DATA = "awaiting_data"
    MEASURING = "measuring"
    MEASURED = "measured"
    INSUFFICIENT_DATA = "insufficient_data"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


class SavingsMeasurementBasis(str, enum.Enum):
    """Granularity at which savings were measured."""

    SERVICE_REGION_ALLOCATED = "service_region_allocated"
    SERVICE_REGION_LEVEL = "service_region_level"
    INSUFFICIENT_DATA = "insufficient_data"
    NOT_APPLICABLE = "not_applicable"


class AuditAction(str, enum.Enum):
    """Actions recorded in the audit log."""

    REQUEST_APPROVAL = "request_approval"
    APPROVE = "approve"
    REJECT = "reject"
    EXECUTE_START = "execute_start"
    EXECUTE_SUCCESS = "execute_success"
    EXECUTE_FAILURE = "execute_failure"

