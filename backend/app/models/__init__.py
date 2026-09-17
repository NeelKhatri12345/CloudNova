"""
SQLAlchemy models — import all models so Alembic metadata is complete.
"""
from app.core.database import Base
from app.models.aws_account import AWSAccount
from app.models.cloud_resource import CloudResource
from app.models.cost_record import CostRecord
from app.models.enums import (
    CostGranularity,
    RecommendationStatus,
    ApprovalStatus,
    AuditAction,
    SavingsMeasurementStatus,
    SavingsMeasurementBasis,
    TerraformStateBackendType,
    TerraformManagementStatus,
    TerraformIndexStatus,
    IacRemediationRunStatus,
)
from app.models.recommendation import Recommendation
from app.models.user import User
from app.models.approval_request import ApprovalRequest
from app.models.audit_log import AuditLog
from app.models.savings_measurement import SavingsMeasurement
from app.models.terraform_binding import TerraformBinding
from app.models.terraform_resource_index import TerraformResourceIndexEntry
from app.models.iac_remediation_run import IacRemediationRun

__all__ = [
    "Base",
    "User",
    "AWSAccount",
    "CloudResource",
    "CostRecord",
    "Recommendation",
    "CostGranularity",
    "RecommendationStatus",
    "ApprovalStatus",
    "AuditAction",
    "ApprovalRequest",
    "AuditLog",
    "SavingsMeasurement",
    "SavingsMeasurementStatus",
    "SavingsMeasurementBasis",
    "TerraformBinding",
    "TerraformResourceIndexEntry",
    "TerraformStateBackendType",
    "TerraformManagementStatus",
    "TerraformIndexStatus",
    "IacRemediationRun",
    "IacRemediationRunStatus",
]

