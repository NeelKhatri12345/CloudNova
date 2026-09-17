"""
Strict plan safety validation for ebs_gp2_to_gp3 (Phase 2B).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Set

from app.services.terraform.plan_parser import ResourceChangeView, TerraformPlanView

RULE_ID = "ebs_gp2_to_gp3"
TF_RESOURCE_TYPE = "aws_ebs_volume"

# Provider-computed metadata that may differ in plan JSON without indicating drift.
_COMPUTED_ATTRIBUTE_IGNORE: Set[str] = frozenset(
    {
        "id",
        "arn",
        "volume_id",
        "tags_all",
    }
)

# Unknown values on these attributes cannot be treated as safe.
_SENSITIVE_UNKNOWN_ATTRIBUTES: Set[str] = frozenset(
    {
        "type",
        "size",
        "availability_zone",
        "encrypted",
        "kms_key_id",
        "snapshot_id",
        "iops",
        "throughput",
        "multi_attach_enabled",
        "tags",
        "tags_all",
    }
)


@dataclass(frozen=True)
class PlanSafetyOutcome:
    safe: bool
    status: str  # safe | unsafe | no_op
    reason_code: Optional[str] = None
    message: Optional[str] = None
    observed_action: Optional[List[str]] = None
    changed_attributes: Optional[List[str]] = None
    rejected_changes: Optional[List[str]] = None


def _is_no_op(actions: List[str]) -> bool:
    return actions == ["no-op"] or actions == []


def validate_ebs_gp2_to_gp3_plan(
    plan: TerraformPlanView,
    *,
    expected_address: str,
) -> PlanSafetyOutcome:
    """Validate that the plan only performs gp2 -> gp3 in-place on the expected address."""
    changes = plan.resource_changes

    for rc in changes:
        actions = list(rc.actions)
        if rc.address == expected_address and set(actions) == {"delete", "create"}:
            return PlanSafetyOutcome(
                safe=False,
                status="unsafe",
                reason_code="replacement_not_allowed",
                message="Plan would replace the EBS volume.",
                observed_action=actions,
            )

    for rc in changes:
        if "delete" in rc.actions:
            return PlanSafetyOutcome(
                safe=False,
                status="unsafe",
                reason_code="destroy_not_allowed",
                message="Plan contains a destroy action.",
                rejected_changes=[rc.address],
            )

    for rc in changes:
        if "create" in rc.actions:
            return PlanSafetyOutcome(
                safe=False,
                status="unsafe",
                reason_code="unexpected_create",
                message="Plan contains a resource create action.",
                rejected_changes=[rc.address],
            )

    meaningful = [rc for rc in changes if not _is_no_op(rc.actions)]

    if not meaningful:
        has_target = any(rc.address == expected_address for rc in changes)
        if has_target:
            return PlanSafetyOutcome(
                safe=True,
                status="no_op",
                reason_code=None,
                message="Plan has no infrastructure changes for the target resource.",
            )
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="target_resource_missing",
            message="Expected Terraform address not present in plan.",
        )

    unrelated = [rc.address for rc in meaningful if rc.address != expected_address]
    if unrelated:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unrelated_resource_change",
            message="Plan modifies resources other than the expected target.",
            rejected_changes=unrelated,
        )

    if len(meaningful) != 1:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unrelated_resource_change",
            message="Plan contains multiple non-no-op resource changes.",
            rejected_changes=[rc.address for rc in meaningful],
        )

    target = meaningful[0]
    if target.address != expected_address:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unrelated_resource_change",
            message="Target address mismatch.",
        )

    if target.resource_type != TF_RESOURCE_TYPE:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="wrong_resource_type",
            message=f"Expected resource type {TF_RESOURCE_TYPE}.",
        )

    actions = list(target.actions)
    if set(actions) == {"delete", "create"} or actions == ["delete", "create"]:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="replacement_not_allowed",
            message="Plan would replace the EBS volume.",
            observed_action=actions,
        )

    if actions != ["update"]:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unexpected_action",
            message="Expected a single in-place update action.",
            observed_action=actions,
        )

    before_type = target.before.get("type")
    after_type = target.after.get("type")
    if before_type != "gp2" or after_type != "gp3":
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unexpected_attribute_change",
            message="Expected type change from gp2 to gp3 only.",
            changed_attributes=["type"],
        )

    unknown_attrs = [
        key
        for key, is_unknown in target.after_unknown.items()
        if is_unknown and key in _SENSITIVE_UNKNOWN_ATTRIBUTES
    ]
    if unknown_attrs:
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unsafe_unknown_value",
            message="Plan contains unknown values for safety-critical attributes.",
            rejected_changes=unknown_attrs,
        )

    for key in set(target.before.keys()) | set(target.after.keys()):
        if key == "type" or key in _COMPUTED_ATTRIBUTE_IGNORE:
            continue
        if target.before.get(key) != target.after.get(key):
            return PlanSafetyOutcome(
                safe=False,
                status="unsafe",
                reason_code="unexpected_attribute_change",
                message=f"Unexpected attribute change: {key}.",
                changed_attributes=[key],
            )

    for key, is_unknown in target.after_unknown.items():
        if not is_unknown or key == "type" or key in _COMPUTED_ATTRIBUTE_IGNORE:
            continue
        if key in _SENSITIVE_UNKNOWN_ATTRIBUTES:
            continue
        return PlanSafetyOutcome(
            safe=False,
            status="unsafe",
            reason_code="unsafe_unknown_value",
            message=f"Unknown value for attribute: {key}.",
            rejected_changes=[key],
        )

    return PlanSafetyOutcome(
        safe=True,
        status="safe",
        observed_action=actions,
        changed_attributes=["type"],
    )
