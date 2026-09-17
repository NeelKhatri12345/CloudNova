"""
Shared Terraform init/plan/show + ebs_gp2_to_gp3 safety validation.

Used by TerraformPlanValidationService and IaC remediation plan workflow.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from app.models.aws_account import AWSAccount
from app.services.terraform.plan_parser import parse_terraform_plan_json
from app.services.terraform.plan_safety_validator import validate_ebs_gp2_to_gp3_plan
from app.services.terraform.plan_workspace import temporary_terraform_workspace
from app.services.terraform.terraform_aws_env import build_terraform_aws_env
from app.services.terraform.terraform_cli import TerraformCliRunner

_PLAN_FILENAME = "cloudnova.tfplan"
_SUPPORTED_RULE = "ebs_gp2_to_gp3"


@dataclass
class PlanExecutionResult:
    success: bool
    safe: bool
    status: str
    reason_code: Optional[str] = None
    message: Optional[str] = None
    terraform_version: Optional[str] = None
    init_succeeded: bool = False
    plan_succeeded: bool = False
    validation_succeeded: bool = False
    observed_action: Optional[List[str]] = None
    changed_attributes: List[str] = field(default_factory=list)
    rejected_changes: List[str] = field(default_factory=list)
    duration_ms: int = 0


def run_ebs_gp2_to_gp3_plan_pipeline(
    cli: TerraformCliRunner,
    file_map: Dict[str, str],
    account: AWSAccount,
    *,
    expected_address: str,
    rule_id: str,
    started_monotonic: float,
    extra_root_files: Optional[Dict[str, str]] = None,
) -> PlanExecutionResult:
    """Run isolated terraform plan and strict safety validation."""
    if rule_id != _SUPPORTED_RULE:
        return PlanExecutionResult(
            success=False,
            safe=False,
            status="failed",
            reason_code="unsupported_rule",
            message="Only ebs_gp2_to_gp3 is supported.",
            duration_ms=_elapsed_ms(started_monotonic),
        )

    if not cli.is_available():
        return PlanExecutionResult(
            success=False,
            safe=False,
            status="unavailable",
            reason_code="terraform_binary_unavailable",
            message="Terraform CLI is not available.",
            duration_ms=_elapsed_ms(started_monotonic),
        )

    terraform_version: Optional[str] = None
    init_ok = False
    plan_ok = False
    validation_ok = False

    terraform_version = cli.read_version()
    env = build_terraform_aws_env(account)

    with temporary_terraform_workspace(file_map, extra_root_files=extra_root_files) as workspace:
        plan_path = workspace / _PLAN_FILENAME
        init_result = cli.init(workspace, env=env)
        if not init_result.success:
            status = "timeout" if init_result.reason_code == "terraform_timeout" else "failed"
            reason = init_result.reason_code or "terraform_init_failed"
            if status == "failed" and reason == "terraform_command_failed":
                reason = "terraform_init_failed"
            return PlanExecutionResult(
                success=False,
                safe=False,
                status=status,
                reason_code=reason,
                message=init_result.message,
                terraform_version=terraform_version,
                init_succeeded=False,
                duration_ms=_elapsed_ms(started_monotonic),
            )
        init_ok = True

        plan_result = cli.plan(workspace, plan_path, env=env)
        if not plan_result.success:
            status = "timeout" if plan_result.reason_code == "terraform_timeout" else "failed"
            reason = plan_result.reason_code or "terraform_plan_failed"
            if status == "failed" and reason == "terraform_command_failed":
                reason = "terraform_plan_failed"
            return PlanExecutionResult(
                success=False,
                safe=False,
                status=status,
                reason_code=reason,
                message=plan_result.message,
                terraform_version=terraform_version,
                init_succeeded=init_ok,
                plan_succeeded=False,
                duration_ms=_elapsed_ms(started_monotonic),
            )
        plan_ok = True

        show_result = cli.show_json(workspace, plan_path, env=env)
        if not show_result.success or show_result.stdout_json is None:
            status = "timeout" if show_result.reason_code == "terraform_timeout" else "failed"
            return PlanExecutionResult(
                success=False,
                safe=False,
                status=status,
                reason_code=show_result.reason_code or "terraform_show_failed",
                message=show_result.message,
                terraform_version=terraform_version,
                init_succeeded=init_ok,
                plan_succeeded=plan_ok,
                duration_ms=_elapsed_ms(started_monotonic),
            )

        try:
            plan_view = parse_terraform_plan_json(show_result.stdout_json)
        except ValueError:
            return PlanExecutionResult(
                success=False,
                safe=False,
                status="failed",
                reason_code="terraform_invalid_plan",
                message="Plan JSON could not be parsed.",
                terraform_version=terraform_version,
                init_succeeded=init_ok,
                plan_succeeded=plan_ok,
                duration_ms=_elapsed_ms(started_monotonic),
            )

        if plan_view.terraform_version:
            terraform_version = plan_view.terraform_version

        outcome = validate_ebs_gp2_to_gp3_plan(plan_view, expected_address=expected_address)
        validation_ok = True

        if outcome.status == "no_op":
            return PlanExecutionResult(
                success=True,
                safe=True,
                status="no_op",
                message=outcome.message,
                terraform_version=terraform_version,
                init_succeeded=init_ok,
                plan_succeeded=plan_ok,
                validation_succeeded=validation_ok,
                duration_ms=_elapsed_ms(started_monotonic),
            )

        if outcome.safe:
            return PlanExecutionResult(
                success=True,
                safe=True,
                status="safe",
                observed_action=outcome.observed_action,
                changed_attributes=outcome.changed_attributes or ["type"],
                terraform_version=terraform_version,
                init_succeeded=init_ok,
                plan_succeeded=plan_ok,
                validation_succeeded=validation_ok,
                duration_ms=_elapsed_ms(started_monotonic),
            )

        return PlanExecutionResult(
            success=True,
            safe=False,
            status="unsafe",
            reason_code=outcome.reason_code or "terraform_safety_validation_failed",
            message=outcome.message,
            observed_action=outcome.observed_action,
            changed_attributes=outcome.changed_attributes or [],
            rejected_changes=outcome.rejected_changes or [],
            terraform_version=terraform_version,
            init_succeeded=init_ok,
            plan_succeeded=plan_ok,
            validation_succeeded=validation_ok,
            duration_ms=_elapsed_ms(started_monotonic),
        )


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def safe_plan_summary_dict(result: PlanExecutionResult, *, expected_address: str) -> dict:
    """Build a JSON-serializable summary without full plan JSON or secrets."""
    return {
        "status": result.status,
        "safe": result.safe,
        "success": result.success,
        "reason_code": result.reason_code,
        "message": result.message,
        "terraform_address": expected_address,
        "terraform_version": result.terraform_version,
        "observed_action": result.observed_action,
        "changed_attributes": result.changed_attributes,
        "rejected_changes": result.rejected_changes,
        "init_succeeded": result.init_succeeded,
        "plan_succeeded": result.plan_succeeded,
        "validation_succeeded": result.validation_succeeded,
        "duration_ms": result.duration_ms,
    }
