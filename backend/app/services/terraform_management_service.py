"""
Terraform management detection and state index refresh.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    AuditAction,
    TerraformIndexStatus,
    TerraformManagementStatus,
    TerraformStateBackendType,
)
from app.models.terraform_binding import TerraformBinding
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.repositories.terraform_resource_index_repository import TerraformResourceIndexRepository
from app.schemas.terraform import (
    TerraformIndexRefreshResponse,
    TerraformManagementStatusResponse,
    TerraformResourceIndexEntryResponse,
)
from app.services.audit_service import AuditService
from app.services.terraform.resource_extractors import CLOUD_TO_TF_TYPES
from app.services.terraform.s3_state_reader import TerraformStateReadError, read_s3_terraform_state
from app.services.terraform.state_parser import detect_duplicate_aws_ids, parse_terraform_state


class TerraformManagementService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.index_repo = TerraformResourceIndexRepository(session)
        self.audit_service = AuditService(session)

    async def _get_owned_account(self, account_id: int, user_id: int):
        account = await self.accounts_repo.get_by_id_for_user(account_id, user_id)
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )
        return account

    async def _get_owned_binding(
        self,
        binding_id: int,
        user_id: int,
    ) -> TerraformBinding:
        binding = await self.binding_repo.get_by_id(binding_id)
        if binding is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Terraform binding not found.",
            )
        await self._get_owned_account(binding.aws_account_id, user_id)
        return binding

    async def refresh_binding_index(
        self,
        user_id: int,
        binding_id: int,
    ) -> TerraformIndexRefreshResponse:
        binding = await self._get_owned_binding(binding_id, user_id)
        if not binding.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Terraform binding is disabled.",
            )
        if binding.state_backend_type != TerraformStateBackendType.S3:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only S3 state backend is supported in this phase.",
            )

        await self.binding_repo.update(binding.id, {
            "index_status": TerraformIndexStatus.REFRESHING,
            "index_error": None,
        })

        account = await self.accounts_repo.get_by_id(binding.aws_account_id)
        fallback_role = account.role_arn if account else None

        try:
            state = await read_s3_terraform_state(
                binding,
                fallback_role_arn=fallback_role,
            )
            parsed = parse_terraform_state(state)
            duplicates = detect_duplicate_aws_ids(parsed)
            if duplicates:
                raise ValueError(
                    "Ambiguous Terraform state: duplicate AWS resource identifiers detected."
                )

            rows = [
                {
                    "terraform_binding_id": binding.id,
                    "aws_account_id": binding.aws_account_id,
                    "terraform_resource_type": entry.terraform_resource_type,
                    "terraform_address": entry.terraform_address,
                    "aws_resource_id": entry.aws_resource_id,
                    "cloud_resource_type": entry.cloud_resource_type,
                    "region": entry.region,
                    "workspace_name": binding.workspace_name,
                    "source": "state",
                }
                for entry in parsed
            ]

            await self.index_repo.delete_by_binding_id(binding.id)
            count = await self.index_repo.bulk_create(rows)
            now = datetime.now(timezone.utc)
            updated = await self.binding_repo.update(binding.id, {
                "index_status": TerraformIndexStatus.SUCCEEDED,
                "last_indexed_at": now,
                "indexed_resource_count": count,
                "index_error": None,
            })
            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.TERRAFORM_STATE_INDEX_REFRESHED,
                target_type="terraform_binding",
                target_id=binding.id,
                details={
                    "aws_account_id": binding.aws_account_id,
                    "indexed_resource_count": count,
                    "index_status": TerraformIndexStatus.SUCCEEDED.value,
                },
            )
            return TerraformIndexRefreshResponse(
                binding_id=binding.id,
                index_status=updated.index_status,
                indexed_resource_count=updated.indexed_resource_count,
                last_indexed_at=updated.last_indexed_at,
                index_error=updated.index_error,
            )
        except Exception as exc:
            safe_error = str(exc)[:500]
            updated = await self.binding_repo.update(binding.id, {
                "index_status": TerraformIndexStatus.FAILED,
                "index_error": safe_error,
            })
            await self.audit_service.log(
                user_id=user_id,
                action=AuditAction.TERRAFORM_STATE_INDEX_REFRESHED,
                target_type="terraform_binding",
                target_id=binding.id,
                details={
                    "aws_account_id": binding.aws_account_id,
                    "index_status": TerraformIndexStatus.FAILED.value,
                    "error": safe_error,
                },
            )
            if isinstance(exc, TerraformStateReadError):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=safe_error,
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=safe_error,
            ) from exc

    async def get_management_status(
        self,
        user_id: int,
        account_id: int,
        resource_id: str,
        resource_type: str,
    ) -> TerraformManagementStatusResponse:
        account = await self._get_owned_account(account_id, user_id)
        bindings = await self.binding_repo.list_by_account_id(
            account.id, enabled_only=True,
        )
        if not bindings:
            return TerraformManagementStatusResponse(
                aws_account_id=account.id,
                resource_id=resource_id,
                resource_type=resource_type,
                management_status=TerraformManagementStatus.UNKNOWN,
                reason="no_terraform_bindings_configured",
            )

        matches = await self.index_repo.find_by_resource(
            account.id, resource_id, resource_type,
        )
        if not matches and resource_type in CLOUD_TO_TF_TYPES:
            matches = await self.index_repo.find_by_resource(
                account.id, resource_id, None,
            )
            matches = [
                m for m in matches
                if m.terraform_resource_type in CLOUD_TO_TF_TYPES[resource_type]
            ]

        if len(matches) > 1:
            binding_ids = {m.terraform_binding_id for m in matches}
            addresses = {m.terraform_address for m in matches}
            if len(binding_ids) > 1 or len(addresses) > 1:
                return TerraformManagementStatusResponse(
                    aws_account_id=account.id,
                    resource_id=resource_id,
                    resource_type=resource_type,
                    management_status=TerraformManagementStatus.UNKNOWN,
                    reason="multiple_terraform_state_matches",
                    matches=[
                        TerraformResourceIndexEntryResponse.model_validate(m)
                        for m in matches
                    ],
                    details={
                        "binding_ids": sorted(binding_ids),
                        "addresses": sorted(addresses),
                    },
                )

        if len(matches) == 1:
            entry = matches[0]
            binding = await self.binding_repo.get_by_id(entry.terraform_binding_id)
            return TerraformManagementStatusResponse(
                aws_account_id=account.id,
                resource_id=resource_id,
                resource_type=resource_type,
                management_status=TerraformManagementStatus.TERRAFORM_MANAGED,
                terraform_binding_id=entry.terraform_binding_id,
                terraform_address=entry.terraform_address,
                terraform_resource_type=entry.terraform_resource_type,
                repository_identifier=binding.repository_identifier if binding else None,
                workspace_name=entry.workspace_name,
                matches=[TerraformResourceIndexEntryResponse.model_validate(entry)],
            )

        refreshed_bindings = [
            b for b in bindings
            if b.index_status == TerraformIndexStatus.SUCCEEDED and b.last_indexed_at
        ]
        if not refreshed_bindings:
            return TerraformManagementStatusResponse(
                aws_account_id=account.id,
                resource_id=resource_id,
                resource_type=resource_type,
                management_status=TerraformManagementStatus.UNKNOWN,
                reason="terraform_index_not_refreshed",
                details={"enabled_bindings": len(bindings)},
            )

        failed_bindings = [
            b for b in bindings if b.index_status == TerraformIndexStatus.FAILED
        ]
        if failed_bindings and not refreshed_bindings:
            return TerraformManagementStatusResponse(
                aws_account_id=account.id,
                resource_id=resource_id,
                resource_type=resource_type,
                management_status=TerraformManagementStatus.UNKNOWN,
                reason="terraform_state_unavailable",
            )

        if resource_type not in CLOUD_TO_TF_TYPES:
            return TerraformManagementStatusResponse(
                aws_account_id=account.id,
                resource_id=resource_id,
                resource_type=resource_type,
                management_status=TerraformManagementStatus.UNKNOWN,
                reason="resource_type_not_supported_for_terraform_detection",
            )

        return TerraformManagementStatusResponse(
            aws_account_id=account.id,
            resource_id=resource_id,
            resource_type=resource_type,
            management_status=TerraformManagementStatus.TERRAFORM_UNMANAGED,
            reason="not_found_in_configured_terraform_state",
            details={"refreshed_bindings": len(refreshed_bindings)},
        )
