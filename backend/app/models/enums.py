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


class ApprovalExecutionMode(str, enum.Enum):
    """How an approved optimization is executed."""

    DIRECT_AWS = "direct_aws"
    TERRAFORM_IAC = "terraform_iac"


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


class TerraformStateBackendType(str, enum.Enum):
    """Supported Terraform state backend types."""

    S3 = "s3"


class TerraformManagementStatus(str, enum.Enum):
    """Whether an AWS resource is managed by configured Terraform state."""

    TERRAFORM_MANAGED = "terraform_managed"
    TERRAFORM_UNMANAGED = "terraform_unmanaged"
    UNKNOWN = "unknown"


class TerraformIndexStatus(str, enum.Enum):
    """Result of the last Terraform state index refresh."""

    IDLE = "idle"
    REFRESHING = "refreshing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AuditAction(str, enum.Enum):
    """Actions recorded in the audit log."""

    REQUEST_APPROVAL = "request_approval"
    APPROVE = "approve"
    REJECT = "reject"
    EXECUTE_START = "execute_start"
    EXECUTE_SUCCESS = "execute_success"
    EXECUTE_FAILURE = "execute_failure"
    TERRAFORM_BINDING_CREATED = "terraform_binding_created"
    TERRAFORM_BINDING_UPDATED = "terraform_binding_updated"
    TERRAFORM_BINDING_DISABLED = "terraform_binding_disabled"
    TERRAFORM_STATE_INDEX_REFRESHED = "terraform_state_index_refreshed"
    GITHUB_REPOSITORY_CONNECTION_TESTED = "github_repository_connection_tested"
    IAC_REMEDIATION_RUN_CREATED = "iac_remediation_run_created"
    IAC_REMEDIATION_RUN_STATUS_CHANGED = "iac_remediation_run_status_changed"
    IAC_REMEDIATION_BRANCH_CREATED = "iac_remediation_branch_created"
    IAC_REMEDIATION_COMMIT_CREATED = "iac_remediation_commit_created"
    IAC_REMEDIATION_PR_CREATED = "iac_remediation_pr_created"
    IAC_REMEDIATION_FAILED = "iac_remediation_failed"
    IAC_REMEDIATION_PLAN_STARTED = "iac_remediation_plan_started"
    IAC_REMEDIATION_PLAN_PASSED = "iac_remediation_plan_passed"
    IAC_REMEDIATION_PLAN_FAILED = "iac_remediation_plan_failed"
    IAC_REMEDIATION_AWAITING_MERGE = "iac_remediation_awaiting_merge"
    IAC_REMEDIATION_MERGE_DETECTED = "iac_remediation_merge_detected"
    IAC_REMEDIATION_APPLYING_ENTERED = "iac_remediation_applying_entered"
    IAC_REMEDIATION_MERGE_CHECK_FAILED = "iac_remediation_merge_check_failed"
    IAC_REMEDIATION_APPLY_STARTED = "iac_remediation_apply_started"
    IAC_REMEDIATION_APPLY_COMPLETED = "iac_remediation_apply_completed"
    IAC_REMEDIATION_APPLY_FAILED = "iac_remediation_apply_failed"
    IAC_REMEDIATION_APPLY_DISPATCHED = "iac_remediation_apply_dispatched"
    IAC_REMEDIATION_APPLY_DISPATCH_FAILED = "iac_remediation_apply_dispatch_failed"


class IacRemediationRunStatus(str, enum.Enum):
    """Lifecycle status for Terraform/IaC remediation runs."""

    GENERATING = "generating"
    PR_CREATED = "pr_created"
    PLAN_RUNNING = "plan_running"
    PLAN_PASSED = "plan_passed"
    PLAN_FAILED = "plan_failed"
    AWAITING_MERGE = "awaiting_merge"
    APPLYING = "applying"
    APPLIED = "applied"
    FAILED = "failed"

