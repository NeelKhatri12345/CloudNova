"""Tests for Terraform CLI runner."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.services.terraform.terraform_cli import TerraformCliRunner


def test_runner_uses_argument_array_not_shell():
    runner = TerraformCliRunner(
        "terraform",
        init_timeout_seconds=30,
        plan_timeout_seconds=30,
        show_timeout_seconds=30,
    )
    workspace = Path("/tmp/ws")
    with patch("app.services.terraform.terraform_cli.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        runner.init(workspace, env={"FOO": "bar"})
        runner.plan(workspace, Path("/tmp/ws/plan.tfplan"), refresh=False)
        kwargs = mock_run.call_args.kwargs
        assert kwargs.get("shell") is False
        assert mock_run.call_args.args[0] == [
            "terraform",
            "plan",
            "-input=false",
            "-no-color",
            "-out",
            str(Path("/tmp/ws/plan.tfplan").resolve()),
            "-refresh=false",
        ]


def test_show_json_parses_output():
    runner = TerraformCliRunner(
        "terraform",
        init_timeout_seconds=30,
        plan_timeout_seconds=30,
        show_timeout_seconds=30,
    )
    payload = {"resource_changes": []}
    with patch("app.services.terraform.terraform_cli.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps(payload),
            stderr="",
        )
        result = runner.show_json(Path("/tmp/ws"), Path("/tmp/ws/plan.tfplan"))
        assert result.success is True
        assert result.stdout_json == payload


def test_timeout_returns_structured_failure():
    runner = TerraformCliRunner(
        "terraform",
        init_timeout_seconds=1,
        plan_timeout_seconds=1,
        show_timeout_seconds=1,
    )
    import subprocess

    with patch(
        "app.services.terraform.terraform_cli.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd=["terraform"], timeout=1),
    ):
        result = runner.plan(Path("/tmp/ws"), Path("/tmp/ws/plan.tfplan"))
        assert result.success is False
        assert result.reason_code == "terraform_timeout"


def test_binary_unavailable():
    runner = TerraformCliRunner(
        "nonexistent-tf-binary-xyz",
        init_timeout_seconds=30,
        plan_timeout_seconds=30,
        show_timeout_seconds=30,
    )
    assert runner.is_available() is False
