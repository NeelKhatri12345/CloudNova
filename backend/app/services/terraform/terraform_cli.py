"""
Injectable Terraform CLI runner (init / plan / show -json only).

Never uses shell=True. Command arguments are fixed — not user-supplied.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Mapping, Optional

from app.services.execution.service import scrub_sensitive_data


@dataclass(frozen=True)
class TerraformCommandResult:
    """Sanitized outcome of a Terraform CLI invocation."""

    success: bool
    exit_code: int
    reason_code: Optional[str] = None
    message: Optional[str] = None
    terraform_version: Optional[str] = None
    stdout_json: Optional[dict] = None


class TerraformCliRunner:
    """Run a minimal subset of Terraform commands for plan safety validation."""

    def __init__(
        self,
        binary: str,
        *,
        init_timeout_seconds: int,
        plan_timeout_seconds: int,
        show_timeout_seconds: int,
    ) -> None:
        self._binary = binary
        self._init_timeout = init_timeout_seconds
        self._plan_timeout = plan_timeout_seconds
        self._show_timeout = show_timeout_seconds

    @property
    def binary(self) -> str:
        return self._binary

    def is_available(self) -> bool:
        if not self._binary or shutil.which(self._binary) is None:
            return False
        try:
            result = subprocess.run(
                [self._binary, "version", "-json"],
                capture_output=True,
                text=True,
                timeout=10,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    def read_version(self) -> Optional[str]:
        try:
            result = subprocess.run(
                [self._binary, "version", "-json"],
                capture_output=True,
                text=True,
                timeout=10,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        try:
            payload = json.loads(result.stdout)
            return str(payload.get("terraform_version") or payload.get("version") or "")
        except json.JSONDecodeError:
            return None

    def init(
        self,
        workspace_dir: Path,
        env: Optional[Mapping[str, str]] = None,
    ) -> TerraformCommandResult:
        return self._run(
            workspace_dir,
            ["init", "-input=false", "-no-color"],
            timeout=self._init_timeout,
            env=env,
            failure_reason="terraform_init_failed",
            timeout_reason="terraform_timeout",
        )

    def plan(
        self,
        workspace_dir: Path,
        plan_file: Path,
        env: Optional[Mapping[str, str]] = None,
        *,
        refresh: bool = True,
    ) -> TerraformCommandResult:
        plan_arg = str(plan_file.resolve())
        args = ["plan", "-input=false", "-no-color", "-out", plan_arg]
        if not refresh:
            args.append("-refresh=false")
        return self._run(
            workspace_dir,
            args,
            timeout=self._plan_timeout,
            env=env,
            failure_reason="terraform_plan_failed",
            timeout_reason="terraform_timeout",
        )

    def show_json(
        self,
        workspace_dir: Path,
        plan_file: Path,
        env: Optional[Mapping[str, str]] = None,
    ) -> TerraformCommandResult:
        plan_arg = str(plan_file.resolve())
        return self._run(
            workspace_dir,
            ["show", "-json", plan_arg],
            capture_stdout=True,
            timeout=self._show_timeout,
            env=env,
            failure_reason="terraform_show_failed",
            timeout_reason="terraform_timeout",
            parse_stdout_json=True,
        )

    def _run(
        self,
        workspace_dir: Path,
        args: list[str],
        *,
        timeout: int,
        env: Optional[Mapping[str, str]],
        failure_reason: str,
        timeout_reason: str,
        capture_stdout: bool = False,
        parse_stdout_json: bool = False,
    ) -> TerraformCommandResult:
        cmd = [self._binary, *args]
        run_env: Optional[Dict[str, str]] = None
        if env is not None:
            run_env = dict(env)

        try:
            completed = subprocess.run(
                cmd,
                cwd=str(workspace_dir),
                env=run_env,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,
            )
        except subprocess.TimeoutExpired:
            return TerraformCommandResult(
                success=False,
                exit_code=-1,
                reason_code=timeout_reason,
                message="Terraform command timed out.",
            )
        except OSError as exc:
            return TerraformCommandResult(
                success=False,
                exit_code=-1,
                reason_code="terraform_binary_unavailable",
                message=scrub_sensitive_data(str(exc)),
            )

        if completed.returncode != 0:
            detail = completed.stderr or completed.stdout or "Terraform command failed."
            return TerraformCommandResult(
                success=False,
                exit_code=completed.returncode,
                reason_code=failure_reason,
                message=scrub_sensitive_data(detail[:500]),
            )

        stdout_json: Optional[dict] = None
        if parse_stdout_json:
            try:
                stdout_json = json.loads(completed.stdout)
            except json.JSONDecodeError:
                return TerraformCommandResult(
                    success=False,
                    exit_code=completed.returncode,
                    reason_code="invalid_plan_json",
                    message="Terraform show -json returned invalid JSON.",
                )

        if capture_stdout and not parse_stdout_json:
            pass

        return TerraformCommandResult(
            success=True,
            exit_code=completed.returncode,
            stdout_json=stdout_json,
        )
