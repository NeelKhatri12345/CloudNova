"""
Terraform change generation orchestration (Phase 2A: ebs_gp2_to_gp3 only).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import TerraformManagementStatus
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.terraform import TerraformChangeGenerationRequest, TerraformChangeResult
from app.services.terraform.generators.ebs_gp2_to_gp3 import RULE_ID as EBS_GP2_TO_GP3_RULE
from app.services.terraform.generators.ebs_gp2_to_gp3 import generate_ebs_gp2_to_gp3_change
from app.services.terraform.hcl_resource_editor import HclResourceEditorError
from app.services.terraform.source_provider import TerraformSourceError, TerraformSourceProvider
from app.services.terraform.source_resolver import resolve_terraform_source_provider
from app.services.terraform_management_service import TerraformManagementService

_SUPPORTED_RULES = frozenset({EBS_GP2_TO_GP3_RULE})
_EBS_VOLUME_TYPE = "ebs:volume"


class TerraformChangeGenerationService:
    """Generate Terraform source changes for Terraform-managed resources."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        source_provider: Optional[TerraformSourceProvider] = None,
    ) -> None:
        self.session = session
        self.management_service = TerraformManagementService(session)
        self.binding_repo = TerraformBindingRepository(session)
        self._source_provider_override = source_provider

    async def generate_change(
        self,
        user_id: int,
        body: TerraformChangeGenerationRequest,
    ) -> TerraformChangeResult:
        now = datetime.now(timezone.utc)
        base = {
            "rule_id": body.rule_id,
            "aws_resource_id": body.resource_id,
            "resource_type": body.resource_type,
            "generated_at": now,
        }

        if body.rule_id not in _SUPPORTED_RULES:
            return TerraformChangeResult(
                success=False,
                change_type="rejected",
                reason="unsupported_rule",
                **base,
            )

        if body.resource_type != _EBS_VOLUME_TYPE:
            return TerraformChangeResult(
                success=False,
                change_type="rejected",
                reason="unsupported_resource_type",
                **base,
            )

        status = await self.management_service.get_management_status(
            user_id,
            body.aws_account_id,
            body.resource_id,
            body.resource_type,
        )

        if status.management_status != TerraformManagementStatus.TERRAFORM_MANAGED:
            return TerraformChangeResult(
                success=False,
                change_type="unavailable",
                reason=status.reason or "terraform_not_managed",
                terraform_address=status.terraform_address,
                terraform_resource_type=status.terraform_resource_type,
                binding_id=status.terraform_binding_id,
                repository_identifier=status.repository_identifier,
                **base,
            )

        if status.terraform_resource_type != "aws_ebs_volume":
            return TerraformChangeResult(
                success=False,
                change_type="rejected",
                reason="wrong_terraform_resource_type",
                terraform_address=status.terraform_address,
                terraform_resource_type=status.terraform_resource_type,
                binding_id=status.terraform_binding_id,
                repository_identifier=status.repository_identifier,
                **base,
            )

        binding = await self.binding_repo.get_by_id(status.terraform_binding_id)
        if binding is None or not binding.is_enabled:
            return TerraformChangeResult(
                success=False,
                change_type="unavailable",
                reason="terraform_binding_unavailable",
                terraform_address=status.terraform_address,
                binding_id=status.terraform_binding_id,
                **base,
            )

        try:
            provider = self._source_provider_override or resolve_terraform_source_provider(binding)
            source_files = await provider.load_tf_files(binding)
            generated = generate_ebs_gp2_to_gp3_change(
                terraform_address=status.terraform_address,
                source_files=source_files,
            )
        except TerraformSourceError as exc:
            return TerraformChangeResult(
                success=False,
                change_type="unavailable",
                reason="terraform_source_unavailable",
                terraform_address=status.terraform_address,
                terraform_resource_type=status.terraform_resource_type,
                binding_id=status.terraform_binding_id,
                repository_identifier=binding.repository_identifier,
                **base,
            )
        except HclResourceEditorError as exc:
            return TerraformChangeResult(
                success=False,
                change_type="rejected",
                reason=exc.code,
                terraform_address=status.terraform_address,
                terraform_resource_type=status.terraform_resource_type,
                binding_id=status.terraform_binding_id,
                repository_identifier=binding.repository_identifier,
                **base,
            )

        change_type = generated["change_type"]
        success = change_type in {"attribute_update", "no_op"}

        return TerraformChangeResult(
            success=success,
            change_type=change_type,
            changed_attributes=generated.get("changed_attributes", []),
            original_value=generated.get("original_value"),
            proposed_value=generated.get("proposed_value"),
            unified_diff=generated.get("unified_diff"),
            reason="already_gp3" if change_type == "no_op" else None,
            terraform_address=generated.get("terraform_address"),
            terraform_resource_type=generated.get("terraform_resource_type"),
            binding_id=status.terraform_binding_id,
            repository_identifier=binding.repository_identifier,
            source_file_path=generated.get("source_file_path"),
            patched_file_relative_path=generated.get("patched_file_relative_path"),
            patched_file_content=generated.get("patched_file_content"),
            **base,
        )
