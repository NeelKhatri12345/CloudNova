"""Unit tests for Terraform plan safety validation (ebs_gp2_to_gp3)."""
from __future__ import annotations

import json
from pathlib import Path

from app.services.terraform.plan_parser import parse_terraform_plan_json
from app.services.terraform.plan_safety_validator import validate_ebs_gp2_to_gp3_plan

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "terraform"


def _load(name: str) -> dict:
    return json.loads((_FIXTURES / name).read_text(encoding="utf-8"))


def _validate(plan: dict, address: str):
    view = parse_terraform_plan_json(plan)
    return validate_ebs_gp2_to_gp3_plan(view, expected_address=address)


def test_safe_gp2_to_gp3_update():
    outcome = _validate(_load("plan_safe_gp2_gp3.json"), "module.storage.aws_ebs_volume.data")
    assert outcome.safe is True
    assert outcome.status == "safe"
    assert outcome.observed_action == ["update"]


def test_exact_address_required():
    outcome = _validate(_load("plan_safe_gp2_gp3.json"), "aws_ebs_volume.data")
    assert outcome.safe is False
    assert outcome.reason_code == "unrelated_resource_change"


def test_module_address_exact_match():
    outcome = _validate(_load("plan_safe_gp2_gp3.json"), "module.storage.aws_ebs_volume.data")
    assert outcome.safe is True


def test_count_index_address():
    plan = {
        "resource_changes": [
            {
                "address": "module.compute.aws_ebs_volume.web[0]",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2"},
                    "after": {"type": "gp3"},
                    "after_unknown": {},
                },
            }
        ]
    }
    outcome = _validate(plan, "module.compute.aws_ebs_volume.web[0]")
    assert outcome.safe is True


def test_for_each_address():
    plan = {
        "resource_changes": [
            {
                "address": 'module.storage["prod"].aws_ebs_volume.data["prod"]',
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2"},
                    "after": {"type": "gp3"},
                    "after_unknown": {},
                },
            }
        ]
    }
    addr = 'module.storage["prod"].aws_ebs_volume.data["prod"]'
    outcome = _validate(plan, addr)
    assert outcome.safe is True


def test_replacement_unsafe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["delete", "create"],
                    "before": {"type": "gp2"},
                    "after": {"type": "gp3"},
                    "after_unknown": {},
                },
            }
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.reason_code == "replacement_not_allowed"


def test_destroy_unsafe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {"actions": ["delete"], "before": {"type": "gp2"}, "after": None},
            }
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.reason_code == "destroy_not_allowed"


def test_unexpected_create():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.new",
                "type": "aws_ebs_volume",
                "change": {"actions": ["create"], "before": None, "after": {"type": "gp3"}},
            }
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.new")
    assert outcome.reason_code == "unexpected_create"


def test_unrelated_resource_update():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2"},
                    "after": {"type": "gp3"},
                    "after_unknown": {},
                },
            },
            {
                "address": "aws_security_group.app",
                "type": "aws_security_group",
                "change": {"actions": ["update"], "before": {}, "after": {}},
            },
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.reason_code == "unrelated_resource_change"


def test_unrelated_destroy():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2"},
                    "after": {"type": "gp3"},
                    "after_unknown": {},
                },
            },
            {
                "address": "aws_security_group.app",
                "type": "aws_security_group",
                "change": {"actions": ["delete"], "before": {}, "after": None},
            },
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.reason_code == "destroy_not_allowed"


def test_type_only_safe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2", "size": 8},
                    "after": {"type": "gp3", "size": 8},
                    "after_unknown": {},
                },
            }
        ]
    }
    assert _validate(plan, "aws_ebs_volume.example").safe is True


def test_type_and_size_unsafe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2", "size": 8},
                    "after": {"type": "gp3", "size": 16},
                    "after_unknown": {},
                },
            }
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.reason_code == "unexpected_attribute_change"


def test_type_and_tags_unsafe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2", "tags": {"a": "1"}},
                    "after": {"type": "gp3", "tags": {"a": "2"}},
                    "after_unknown": {},
                },
            }
        ]
    }
    assert _validate(plan, "aws_ebs_volume.example").reason_code == "unexpected_attribute_change"


def test_encryption_change_unsafe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2", "encrypted": False},
                    "after": {"type": "gp3", "encrypted": True},
                    "after_unknown": {},
                },
            }
        ]
    }
    assert _validate(plan, "aws_ebs_volume.example").reason_code == "unexpected_attribute_change"


def test_unknown_type_unsafe():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2"},
                    "after": {"type": "gp3"},
                    "after_unknown": {"type": True},
                },
            }
        ]
    }
    assert _validate(plan, "aws_ebs_volume.example").reason_code == "unsafe_unknown_value"


def test_computed_id_ignored():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["update"],
                    "before": {"type": "gp2", "id": "vol-1"},
                    "after": {"type": "gp3", "id": "vol-1"},
                    "after_unknown": {},
                },
            }
        ]
    }
    assert _validate(plan, "aws_ebs_volume.example").safe is True


def test_no_op_plan():
    plan = {
        "resource_changes": [
            {
                "address": "aws_ebs_volume.example",
                "type": "aws_ebs_volume",
                "change": {
                    "actions": ["no-op"],
                    "before": {"type": "gp3"},
                    "after": {"type": "gp3"},
                    "after_unknown": {},
                },
            }
        ]
    }
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.status == "no_op"


def test_target_missing():
    plan = {"resource_changes": []}
    outcome = _validate(plan, "aws_ebs_volume.example")
    assert outcome.reason_code == "target_resource_missing"


def test_malformed_plan_json():
    import pytest

    with pytest.raises(ValueError):
        parse_terraform_plan_json([])  # type: ignore[arg-type]
