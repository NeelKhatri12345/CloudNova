"""
ExecutionResult — normalised output from an OptimizationExecutor.

This schema is:
  - stored in ApprovalRequest.execution_result (JSONB)
  - returned by ExecutionService
  - never tied to a specific executor's internal representation
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class ExecutionResult(BaseModel):
    """Normalised result returned by every OptimizationExecutor."""

    success: bool = Field(
        description="True when the action succeeded (or would succeed in dry-run)."
    )
    dry_run: bool = Field(description="True when no real AWS mutation was performed.")
    action: str = Field(
        description="Machine-readable name of the action that was (or would be) taken."
    )
    rule_id: str = Field(description="The rule that triggered the execution.")
    resource_id: str = Field(description="AWS resource identifier targeted by the action.")
    resource_type: str = Field(description="AWS resource type (e.g. 'ebs:volume').")
    region: str = Field(description="AWS region where the resource lives.")
    message: str = Field(description="Human-readable summary of the outcome.")
    details: Dict[str, Any] = Field(
        default_factory=dict,
        description="Additional structured context (volume type, instance state, etc.).",
    )
    error: Optional[str] = Field(
        default=None,
        description="Error message when success=False. Null on successful dry-runs.",
    )
    executed_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(),
        description="ISO-8601 timestamp of when execute() was called.",
    )

    def to_dict(self) -> Dict[str, Any]:
        """Serialise to a plain dict suitable for JSONB storage."""
        return self.model_dump()
