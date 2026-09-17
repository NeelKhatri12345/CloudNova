#!/usr/bin/env python3
"""
CloudNova Terraform plan safety gate (stdlib only).

Copy this file into your Terraform repository at:
  .cloudnova/gate/plan_safety_gate.py

Enforces ebs_gp2_to_gp3 plan safety before terraform apply in GitHub Actions.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Set


def _parse_plan(payload: dict) -> List[dict]:
    raw = payload.get("resource_changes") or []
    out: List[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        change = item.get("change") or {}
        actions = change.get("actions") or []
        out.append(
            {
                "address": str(item.get("address") or ""),
                "type": str(item.get("type") or ""),
                "actions": [str(a) for a in actions],
                "before": change.get("before") if isinstance(change.get("before"), dict) else {},
                "after": change.get("after") if isinstance(change.get("after"), dict) else {},
                "after_unknown": (
                    change.get("after_unknown")
                    if isinstance(change.get("after_unknown"), dict)
                    else {}
                ),
            }
        )
    return out


def validate_ebs_gp2_to_gp3(plan: dict, expected_address: str) -> tuple[bool, str]:
    changes = _parse_plan(plan)
    for rc in changes:
        if rc["address"] == expected_address and set(rc["actions"]) == {"delete", "create"}:
            return False, "replacement_not_allowed"
    for rc in changes:
        if "delete" in rc["actions"]:
            return False, "destroy_not_allowed"
    for rc in changes:
        if "create" in rc["actions"]:
            return False, "unexpected_create"
    meaningful = [rc for rc in changes if rc["actions"] not in ([], ["no-op"])]
    if not meaningful:
        return True, "no_op"
    unrelated = [rc["address"] for rc in meaningful if rc["address"] != expected_address]
    if unrelated or len(meaningful) != 1:
        return False, "unrelated_resource_change"
    target = meaningful[0]
    if target["type"] != "aws_ebs_volume" or target["actions"] != ["update"]:
        return False, "unexpected_action"
    if target["before"].get("type") != "gp2" or target["after"].get("type") != "gp3":
        return False, "unexpected_attribute_change"
    for key in set(target["before"]) | set(target["after"]):
        if key in ("type", "id", "arn", "volume_id", "tags_all"):
            continue
        if target["before"].get(key) != target["after"].get(key):
            return False, "unexpected_attribute_change"
    return True, "safe"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-json", required=True)
    parser.add_argument("--rule", required=True)
    parser.add_argument("--address", required=True)
    args = parser.parse_args()
    if args.rule != "ebs_gp2_to_gp3":
        print(f"unsupported rule: {args.rule}", file=sys.stderr)
        return 2
    with open(args.plan_json, encoding="utf-8") as fh:
        plan = json.load(fh)
    ok, code = validate_ebs_gp2_to_gp3(plan, args.address)
    if not ok:
        print(f"plan safety gate failed: {code}", file=sys.stderr)
        return 1
    print("plan safety gate passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
