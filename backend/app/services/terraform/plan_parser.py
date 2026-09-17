"""
Parse Terraform plan JSON (terraform show -json) into a minimal internal view.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ResourceChangeView:
    address: str
    resource_type: str
    actions: List[str]
    before: Dict[str, Any]
    after: Dict[str, Any]
    after_unknown: Dict[str, Any]


@dataclass(frozen=True)
class TerraformPlanView:
    resource_changes: List[ResourceChangeView] = field(default_factory=list)
    terraform_version: Optional[str] = None


def parse_terraform_plan_json(payload: dict) -> TerraformPlanView:
    """Defensively parse plan JSON from terraform show -json."""
    if not isinstance(payload, dict):
        raise ValueError("invalid_plan_json")

    plan_block = payload.get("planned_values") or payload
    terraform_version = payload.get("terraform_version")
    if terraform_version is not None:
        terraform_version = str(terraform_version)

    raw_changes = payload.get("resource_changes")
    if raw_changes is None:
        raw_changes = []

    changes: List[ResourceChangeView] = []
    for item in raw_changes:
        if not isinstance(item, dict):
            continue
        address = str(item.get("address") or "")
        resource_type = str(item.get("type") or "")
        change = item.get("change") or {}
        if not isinstance(change, dict):
            change = {}
        actions_raw = change.get("actions") or []
        actions = [str(a) for a in actions_raw] if isinstance(actions_raw, list) else []
        before = change.get("before") if isinstance(change.get("before"), dict) else {}
        after = change.get("after") if isinstance(change.get("after"), dict) else {}
        after_unknown = (
            change.get("after_unknown")
            if isinstance(change.get("after_unknown"), dict)
            else {}
        )
        changes.append(
            ResourceChangeView(
                address=address,
                resource_type=resource_type,
                actions=actions,
                before=before,
                after=after,
                after_unknown=after_unknown,
            )
        )

    return TerraformPlanView(
        resource_changes=changes,
        terraform_version=terraform_version,
    )
