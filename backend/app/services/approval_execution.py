"""Approval execution mode helpers (Phase 3D-2C)."""
from __future__ import annotations

from app.models.enums import ApprovalExecutionMode
from app.services.terraform.generators.ebs_gp2_to_gp3 import RULE_ID as EBS_GP2_TO_GP3_RULE

TERRAFORM_IAC_SUPPORTED_RULE_IDS = frozenset({EBS_GP2_TO_GP3_RULE})


def validate_execution_mode_for_rule(
    execution_mode: ApprovalExecutionMode,
    rule_id: str,
) -> None:
    if execution_mode != ApprovalExecutionMode.TERRAFORM_IAC:
        return
    if rule_id not in TERRAFORM_IAC_SUPPORTED_RULE_IDS:
        raise ValueError(
            f"Terraform IaC execution is not supported for rule '{rule_id}'. "
            f"Supported rules: {', '.join(sorted(TERRAFORM_IAC_SUPPORTED_RULE_IDS))}."
        )
