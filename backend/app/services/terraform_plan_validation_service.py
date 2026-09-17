"""
Terraform plan execution and strict plan safety validation (Phase 2B: ebs_gp2_to_gp3).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.async_utils import run_blocking
from app.core.config import get_settings
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.terraform import (
    TerraformChangeGenerationRequest,
    TerraformPlanValidationRequest,
    TerraformPlanValidationResult,
)
from app.services.terraform.plan_parser import parse_terraform_plan_json
from app.services.terraform.plan_safety_validator import validate_ebs_gp2_to_gp3_plan
from app.services.terraform.plan_workspace import (
    build_workspace_file_map,
    temporary_terraform_workspace,
)
from app.services.terraform.terraform_aws_env import build_terraform_aws_env
from app.services.terraform.terraform_cli import TerraformCliRunner
from app.services.terraform.source_resolver import resolve_terraform_source_provider
from app.services.terraform_change_generation_service import TerraformChangeGenerationService

_PLAN_FILENAME = "cloudnova.tfplan"
_SUPPORTED_RULE = "ebs_gp2_to_gp3"


class TerraformPlanValidationService:
    """Run isolated terraform plan and validate safety for ebs_gp2_to_gp3."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        change_service: Optional[TerraformChangeGenerationService] = None,
        cli_runner: Optional[TerraformCliRunner] = None,
    ) -> None:
        self.session = session
        self.change_service = change_service or TerraformChangeGenerationService(session)
        self.account_repo = AWSAccountRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        settings = get_settings()
        self._cli = cli_runner or TerraformCliRunner(
            settings.TERRAFORM_BINARY_PATH,
            init_timeout_seconds=settings.TERRAFORM_INIT_TIMEOUT_SECONDS,
            plan_timeout_seconds=settings.TERRAFORM_PLAN_TIMEOUT_SECONDS,
            show_timeout_seconds=settings.TERRAFORM_SHOW_TIMEOUT_SECONDS,
        )

    async def validate_plan(
        self,
        user_id: int,
        body: TerraformPlanValidationRequest,
    ) -> TerraformPlanValidationResult:
        started = time.monotonic()
        now = datetime.now(timezone.utc)
        base = {
            "rule_id": body.rule_id,
            "aws_resource_id": body.resource_id,
            "resource_type": body.resource_type,
            "generated_at": now,
        }

        if body.rule_id != _SUPPORTED_RULE:
            return self._result(
                success=False,
                safe=False,
                status="failed",
                reason_code="unsupported_rule",
                message="Only ebs_gp2_to_gp3 is supported.",
                duration_ms=self._elapsed_ms(started),
                **base,
            )

        account = await self.account_repo.get_by_id_for_user(body.aws_account_id, user_id)
        if account is None:
            return self._result(
                success=False,
                safe=False,
                status="unavailable",
                reason_code="account_not_found",
                message="AWS account not found.",
                duration_ms=self._elapsed_ms(started),
                **base,
            )

        gen_request = TerraformChangeGenerationRequest(
            aws_account_id=body.aws_account_id,
            resource_id=body.resource_id,
            resource_type=body.resource_type,
            rule_id=body.rule_id,
        )
        change = await self.change_service.generate_change(user_id, gen_request)

        common = {
            **base,
            "terraform_address": change.terraform_address,
            "terraform_resource_type": change.terraform_resource_type,
            "binding_id": change.binding_id,
            "source_file_path": change.source_file_path,
            "expected_change": {"type": "gp2", "proposed": "gp3"},
        }

        if not change.success or change.change_type in {"rejected", "unavailable"}:
            return self._result(
                success=False,
                safe=False,
                status="failed",
                reason_code="source_generation_failed",
                message=change.reason or "Terraform change generation failed.",
                duration_ms=self._elapsed_ms(started),
                **common,
            )

        if change.change_type == "no_op":
            return self._result(
                success=True,
                safe=True,
                status="no_op",
                reason_code=change.reason or "already_gp3",
                message="No Terraform plan required; target is already gp3.",
                duration_ms=self._elapsed_ms(started),
                **common,
            )

        if (
            change.patched_file_content is None
            or change.patched_file_relative_path is None
            or change.terraform_address is None
        ):
            return self._result(
                success=False,
                safe=False,
                status="failed",
                reason_code="source_generation_failed",
                message="Patched Terraform source unavailable for plan.",
                duration_ms=self._elapsed_ms(started),
                **common,
            )

        binding = await self.binding_repo.get_by_id(change.binding_id)
        if binding is None:
            return self._result(
                success=False,
                safe=False,
                status="unavailable",
                reason_code="terraform_binding_unavailable",
                message="Terraform binding unavailable.",
                duration_ms=self._elapsed_ms(started),
                **common,
            )

        if not await run_blocking(self._cli.is_available):
            return self._result(
                success=False,
                safe=False,
                status="unavailable",
                reason_code="terraform_binary_unavailable",
                message="Terraform CLI is not available.",
                duration_ms=self._elapsed_ms(started),
                **common,
            )

        try:
            provider = (
                self.change_service._source_provider_override
                or resolve_terraform_source_provider(binding)
            )
            source_files = await provider.load_tf_files(binding)
        except Exception:
            return self._result(
                success=False,
                safe=False,
                status="unavailable",
                reason_code="terraform_source_unavailable",
                message="Terraform source could not be loaded for plan workspace.",
                duration_ms=self._elapsed_ms(started),
                **common,
            )

        file_map = build_workspace_file_map(
            source_files,
            patched_relative_path=change.patched_file_relative_path,
            patched_content=change.patched_file_content,
        )

        terraform_version: Optional[str] = None
        init_ok = False
        plan_ok = False
        validation_ok = False

        def _run_plan_pipeline() -> TerraformPlanValidationResult:
            nonlocal terraform_version, init_ok, plan_ok, validation_ok
            terraform_version = self._cli.read_version()
            env = build_terraform_aws_env(account)

            with temporary_terraform_workspace(file_map) as workspace:
                plan_path = workspace / _PLAN_FILENAME
                init_result = self._cli.init(workspace, env=env)
                if not init_result.success:
                    status = (
                        "timeout"
                        if init_result.reason_code == "terraform_timeout"
                        else "failed"
                    )
                    return self._result(
                        success=False,
                        safe=False,
                        status=status,
                        reason_code=init_result.reason_code,
                        message=init_result.message,
                        terraform_version=terraform_version,
                        init_succeeded=False,
                        duration_ms=self._elapsed_ms(started),
                        **common,
                    )
                init_ok = True

                plan_result = self._cli.plan(workspace, plan_path, env=env)
                if not plan_result.success:
                    status = (
                        "timeout"
                        if plan_result.reason_code == "terraform_timeout"
                        else "failed"
                    )
                    return self._result(
                        success=False,
                        safe=False,
                        status=status,
                        reason_code=plan_result.reason_code,
                        message=plan_result.message,
                        terraform_version=terraform_version,
                        init_succeeded=init_ok,
                        plan_succeeded=False,
                        duration_ms=self._elapsed_ms(started),
                        **common,
                    )
                plan_ok = True

                show_result = self._cli.show_json(workspace, plan_path, env=env)
                if not show_result.success or show_result.stdout_json is None:
                    status = (
                        "timeout"
                        if show_result.reason_code == "terraform_timeout"
                        else "failed"
                    )
                    return self._result(
                        success=False,
                        safe=False,
                        status=status,
                        reason_code=show_result.reason_code or "terraform_show_failed",
                        message=show_result.message,
                        terraform_version=terraform_version,
                        init_succeeded=init_ok,
                        plan_succeeded=plan_ok,
                        duration_ms=self._elapsed_ms(started),
                        **common,
                    )

                try:
                    plan_view = parse_terraform_plan_json(show_result.stdout_json)
                except ValueError:
                    return self._result(
                        success=False,
                        safe=False,
                        status="failed",
                        reason_code="invalid_plan_json",
                        message="Plan JSON could not be parsed.",
                        terraform_version=terraform_version,
                        init_succeeded=init_ok,
                        plan_succeeded=plan_ok,
                        duration_ms=self._elapsed_ms(started),
                        **common,
                    )

                if plan_view.terraform_version:
                    terraform_version = plan_view.terraform_version

                outcome = validate_ebs_gp2_to_gp3_plan(
                    plan_view,
                    expected_address=change.terraform_address,
                )
                validation_ok = True

                if outcome.status == "no_op":
                    return self._result(
                        success=True,
                        safe=True,
                        status="no_op",
                        message=outcome.message,
                        terraform_version=terraform_version,
                        init_succeeded=init_ok,
                        plan_succeeded=plan_ok,
                        validation_succeeded=validation_ok,
                        duration_ms=self._elapsed_ms(started),
                        **common,
                    )

                if outcome.safe:
                    return self._result(
                        success=True,
                        safe=True,
                        status="safe",
                        observed_action=outcome.observed_action,
                        changed_attributes=outcome.changed_attributes or ["type"],
                        terraform_version=terraform_version,
                        init_succeeded=init_ok,
                        plan_succeeded=plan_ok,
                        validation_succeeded=validation_ok,
                        duration_ms=self._elapsed_ms(started),
                        **common,
                    )

                return self._result(
                    success=True,
                    safe=False,
                    status="unsafe",
                    reason_code=outcome.reason_code,
                    message=outcome.message,
                    observed_action=outcome.observed_action,
                    changed_attributes=outcome.changed_attributes or [],
                    rejected_changes=outcome.rejected_changes or [],
                    terraform_version=terraform_version,
                    init_succeeded=init_ok,
                    plan_succeeded=plan_ok,
                    validation_succeeded=validation_ok,
                    duration_ms=self._elapsed_ms(started),
                    **common,
                )

        return await run_blocking(_run_plan_pipeline)

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        return int((time.monotonic() - started) * 1000)

    @staticmethod
    def _result(
        *,
        success: bool,
        safe: bool,
        status: str,
        rule_id: str,
        aws_resource_id: str,
        resource_type: str,
        generated_at: datetime,
        duration_ms: Optional[int] = None,
        **kwargs,
    ) -> TerraformPlanValidationResult:
        return TerraformPlanValidationResult(
            success=success,
            safe=safe,
            status=status,
            rule_id=rule_id,
            aws_resource_id=aws_resource_id,
            resource_type=resource_type,
            generated_at=generated_at,
            duration_ms=duration_ms,
            **kwargs,
        )
