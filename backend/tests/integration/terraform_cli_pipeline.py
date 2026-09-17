"""
Shared helpers for real Terraform CLI integration tests (Phase 2C).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services.terraform.generators.ebs_gp2_to_gp3 import generate_ebs_gp2_to_gp3_change
from app.services.terraform.plan_parser import parse_terraform_plan_json
from app.services.terraform.plan_safety_validator import validate_ebs_gp2_to_gp3_plan
from app.services.terraform.plan_workspace import (
    build_workspace_file_map,
    temporary_terraform_workspace,
)
from app.services.terraform.source_provider import TerraformSourceFile
from app.services.terraform.terraform_cli import TerraformCliRunner, TerraformCommandResult

_FIXTURES_ROOT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "terraform" / "cli_integration"
)
_PLAN_FILE = "cloudnova.tfplan"
_STATE_TEMPLATE = "terraform.tfstate.template.json"
_AWS_ENV_KEYS = (
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_PROFILE",
    "AWS_SHARED_CREDENTIALS_FILE",
    "AWS_CONFIG_FILE",
)


@dataclass(frozen=True)
class RealCliPipelineResult:
    init: TerraformCommandResult
    plan: TerraformCommandResult
    show: TerraformCommandResult
    plan_json: dict
    safety_status: str
    safety_safe: bool
    safety_reason: Optional[str]
    terraform_version: Optional[str]


def fixtures_root() -> Path:
    return _FIXTURES_ROOT


def load_fixture_source_files(fixture_dir: Path) -> List[TerraformSourceFile]:
    files: List[TerraformSourceFile] = []
    for path in sorted(fixture_dir.glob("*.tf")):
        files.append(
            TerraformSourceFile(
                relative_path=path.name,
                content=path.read_text(encoding="utf-8"),
            )
        )
    if not files:
        raise FileNotFoundError(f"No .tf files under {fixture_dir}")
    return files


def fixture_content_hashes(fixture_dir: Path) -> Dict[str, int]:
    hashes: Dict[str, int] = {}
    for path in fixture_dir.iterdir():
        if path.is_file():
            hashes[path.name] = hash(path.read_bytes())
    return hashes


def build_runner() -> TerraformCliRunner:
    settings = get_settings()
    return TerraformCliRunner(
        settings.TERRAFORM_BINARY_PATH,
        init_timeout_seconds=settings.TERRAFORM_INIT_TIMEOUT_SECONDS,
        plan_timeout_seconds=settings.TERRAFORM_PLAN_TIMEOUT_SECONDS,
        show_timeout_seconds=settings.TERRAFORM_SHOW_TIMEOUT_SECONDS,
    )


def isolated_terraform_env() -> Dict[str, str]:
    """Process env without real AWS credentials (provider uses skip flags in fixture)."""
    env = dict(os.environ)
    for key in _AWS_ENV_KEYS:
        env.pop(key, None)
    env["AWS_EC2_METADATA_DISABLED"] = "true"
    env["TF_IN_AUTOMATION"] = "true"
    cache_dir = fixtures_root() / ".plugin-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    env["TF_PLUGIN_CACHE_DIR"] = str(cache_dir.resolve())
    return env


def resource_changes_json_blob(plan_json: dict) -> str:
    """
    JSON text for resource_changes only — the subtree Phase 2B parses for safety.

    Full plan JSON also includes configuration.provider_config (provider block literals);
    that is not part of CloudNova's plan validation surface.
    """
    return json.dumps(plan_json.get("resource_changes") or [])


def extra_workspace_files(fixture_dir: Path) -> Dict[str, str]:
    extra: Dict[str, str] = {}
    state_template = fixture_dir / _STATE_TEMPLATE
    if state_template.is_file():
        extra["terraform.tfstate"] = state_template.read_text(encoding="utf-8")
    for lock_file in (
        fixture_dir / ".terraform.lock.hcl",
        fixtures_root() / ".terraform.lock.hcl",
    ):
        if lock_file.is_file():
            extra[".terraform.lock.hcl"] = lock_file.read_text(encoding="utf-8")
            break
    return extra


def run_phase2c_cli_pipeline(
    fixture_name: str,
    *,
    terraform_address: str = "aws_ebs_volume.example",
    refresh: bool = False,
) -> RealCliPipelineResult:
    """
    Phase 2A patch → temp workspace → real terraform init/plan/show → parser → validator.
    """
    fixture_dir = fixtures_root() / fixture_name
    if not fixture_dir.is_dir():
        raise FileNotFoundError(fixture_dir)

    runner = build_runner()
    if not runner.is_available():
        raise RuntimeError("terraform_binary_unavailable")

    source_files = load_fixture_source_files(fixture_dir)
    generated = generate_ebs_gp2_to_gp3_change(
        terraform_address=terraform_address,
        source_files=source_files,
    )
    if generated["change_type"] != "attribute_update":
        raise RuntimeError(f"unexpected change_type: {generated['change_type']}")

    file_map = build_workspace_file_map(
        source_files,
        patched_relative_path=generated["patched_file_relative_path"],
        patched_content=generated["patched_file_content"],
    )
    env = isolated_terraform_env()

    with temporary_terraform_workspace(
        file_map,
        extra_root_files=extra_workspace_files(fixture_dir),
    ) as workspace:
        init_result = runner.init(workspace, env=env)
        if not init_result.success:
            return RealCliPipelineResult(
                init=init_result,
                plan=TerraformCommandResult(success=False, exit_code=-1),
                show=TerraformCommandResult(success=False, exit_code=-1),
                plan_json={},
                safety_status="failed",
                safety_safe=False,
                safety_reason=init_result.reason_code,
                terraform_version=runner.read_version(),
            )

        plan_path = workspace / _PLAN_FILE
        plan_result = runner.plan(workspace, plan_path, env=env, refresh=refresh)
        if not plan_result.success:
            return RealCliPipelineResult(
                init=init_result,
                plan=plan_result,
                show=TerraformCommandResult(success=False, exit_code=-1),
                plan_json={},
                safety_status="failed",
                safety_safe=False,
                safety_reason=plan_result.reason_code,
                terraform_version=runner.read_version(),
            )

        show_result = runner.show_json(workspace, plan_path, env=env)
        if not show_result.success or show_result.stdout_json is None:
            return RealCliPipelineResult(
                init=init_result,
                plan=plan_result,
                show=show_result,
                plan_json={},
                safety_status="failed",
                safety_safe=False,
                safety_reason=show_result.reason_code,
                terraform_version=runner.read_version(),
            )

        plan_json = show_result.stdout_json
        plan_view = parse_terraform_plan_json(plan_json)
        outcome = validate_ebs_gp2_to_gp3_plan(
            plan_view,
            expected_address=terraform_address,
        )

        return RealCliPipelineResult(
            init=init_result,
            plan=plan_result,
            show=show_result,
            plan_json=plan_json,
            safety_status=outcome.status,
            safety_safe=outcome.safe,
            safety_reason=outcome.reason_code,
            terraform_version=plan_view.terraform_version or runner.read_version(),
        )


def terraform_version_from_cli(runner: TerraformCliRunner) -> Optional[str]:
    version = runner.read_version()
    if version:
        return version
    return None


def parse_semver_major_minor(version: str) -> Optional[tuple[int, int]]:
    match = re.match(r"^(\d+)\.(\d+)", version.strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))
