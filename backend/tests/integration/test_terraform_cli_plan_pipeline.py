"""
Real Terraform CLI integration tests (Phase 2C).

Exercises TerraformCliRunner, plan parser, and safety validator with the actual
terraform binary. Skips when Terraform or provider plugins are unavailable.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.services.terraform.terraform_cli import TerraformCliRunner
from tests.integration.terraform_cli_pipeline import (
    build_runner,
    fixture_content_hashes,
    fixtures_root,
    parse_semver_major_minor,
    resource_changes_json_blob,
    run_phase2c_cli_pipeline,
    terraform_version_from_cli,
)

pytestmark = pytest.mark.terraform_cli

_SAFE_FIXTURE = "safe_gp2_to_gp3"
_UNSAFE_FIXTURE = "unsafe_size_and_type"
_ADDRESS = "aws_ebs_volume.example"


@pytest.fixture(scope="module")
def terraform_runner() -> TerraformCliRunner:
    return build_runner()


@pytest.fixture(scope="module")
def require_terraform(terraform_runner: TerraformCliRunner) -> TerraformCliRunner:
    if not terraform_runner.is_available():
        pytest.skip("Terraform CLI not available on PATH")
    version = terraform_version_from_cli(terraform_runner)
    if version:
        parsed = parse_semver_major_minor(version)
        if parsed and parsed < (1, 5):
            pytest.skip(f"Terraform {version} is below required 1.5.x")
    return terraform_runner


def _skip_if_init_or_provider_blocked(result) -> None:
    if result.init.success:
        return
    code = result.init.reason_code or ""
    msg = (result.init.message or "").lower()
    if code in {"terraform_binary_unavailable", "terraform_timeout"}:
        pytest.skip(result.init.message or code)
    if "provider" in msg or "registry" in msg or "init" in msg:
        pytest.skip(
            "terraform init failed (provider plugin not cached / network unavailable): "
            f"{result.init.message}"
        )
    pytest.fail(f"terraform init failed unexpectedly: {result.init.message}")


def test_real_cli_safe_gp2_to_gp3_pipeline(require_terraform):
    fixture_dir = fixtures_root() / _SAFE_FIXTURE
    before = fixture_content_hashes(fixture_dir)

    result = run_phase2c_cli_pipeline(_SAFE_FIXTURE, terraform_address=_ADDRESS, refresh=False)
    _skip_if_init_or_provider_blocked(result)

    assert result.plan.success is True
    assert result.show.success is True
    assert result.safety_safe is True
    assert result.safety_status == "safe"

    changes = result.plan_json.get("resource_changes") or []
    assert isinstance(changes, list)
    target = next((c for c in changes if c.get("address") == _ADDRESS), None)
    assert target is not None, "expected resource in real plan JSON"
    assert target.get("type") == "aws_ebs_volume"

    change = target.get("change") or {}
    actions = change.get("actions") or []
    assert actions == ["update"]
    assert change.get("before", {}).get("type") == "gp2"
    assert change.get("after", {}).get("type") == "gp3"

    for item in changes:
        item_actions = (item.get("change") or {}).get("actions") or []
        assert "delete" not in item_actions
        assert "create" not in item_actions

    non_target = [c for c in changes if c.get("address") != _ADDRESS]
    for other in non_target:
        other_actions = (other.get("change") or {}).get("actions") or []
        assert other_actions in ([], ["no-op"])

    # Phase 2B only inspects resource_changes; provider_config is not exposed via API.
    changes_blob = resource_changes_json_blob(result.plan_json)
    assert "AKIA" not in changes_blob
    provider_cfg = (result.plan_json.get("configuration") or {}).get("provider_config") or {}
    for entry in provider_cfg.values():
        expressions = entry.get("expressions") or {}
        assert "access_key" not in expressions
        assert "secret_key" not in expressions
        assert "token" not in expressions

    after = fixture_content_hashes(fixture_dir)
    assert before == after
    assert not (fixture_dir / ".terraform").exists()
    assert not (fixture_dir / "terraform.tfstate").exists()
    assert not (fixture_dir / "cloudnova.tfplan").exists()


def test_real_cli_unsafe_size_change_with_type_patch(require_terraform):
    result = run_phase2c_cli_pipeline(_UNSAFE_FIXTURE, terraform_address=_ADDRESS, refresh=False)
    _skip_if_init_or_provider_blocked(result)

    assert result.plan.success is True
    assert result.safety_safe is False
    assert result.safety_status == "unsafe"
    assert result.safety_reason == "unexpected_attribute_change"


def test_subprocess_uses_fixed_argv_not_shell():
    from unittest.mock import MagicMock

    runner = build_runner()
    workspace = Path(__file__).resolve().parent
    with patch("app.services.terraform.terraform_cli.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        runner.init(workspace, env={"PATH": "/usr/bin"})
        runner.plan(workspace, workspace / "plan.tfplan", env={"PATH": "/usr/bin"}, refresh=False)

    assert mock_run.call_count >= 2
    for call in mock_run.call_args_list:
        cmd = call.args[0]
        kwargs = call.kwargs
        assert kwargs.get("shell") is False
        assert isinstance(cmd, list)
        assert "apply" not in cmd
        assert "destroy" not in cmd
        assert "import" not in cmd
