"""
Terraform binding configuration service.
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AuditAction, TerraformStateBackendType
from app.models.terraform_binding import TerraformBinding
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.terraform import (
    TerraformBindingCreate,
    TerraformBindingListResponse,
    TerraformBindingResponse,
    TerraformBindingUpdate,
)
from app.services.audit_service import AuditService
from app.services.terraform.source_resolver import binding_uses_github_source


class TerraformBindingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.accounts_repo = AWSAccountRepository(session)
        self.binding_repo = TerraformBindingRepository(session)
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

    @staticmethod
    def _to_response(binding: TerraformBinding) -> TerraformBindingResponse:
        return TerraformBindingResponse.model_validate(binding).model_copy(
            update={"github_connected": binding_uses_github_source(binding)},
        )

    async def create_binding(
        self,
        user_id: int,
        body: TerraformBindingCreate,
    ) -> TerraformBindingResponse:
        await self._get_owned_account(body.aws_account_id, user_id)
        if body.state_backend_type != TerraformStateBackendType.S3:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only S3 state backend is supported in this phase.",
            )

        binding = await self.binding_repo.create(body.model_dump())
        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.TERRAFORM_BINDING_CREATED,
            target_type="terraform_binding",
            target_id=binding.id,
            details={
                "aws_account_id": binding.aws_account_id,
                "name": binding.name,
                "state_backend_type": binding.state_backend_type.value,
                "repository_identifier": binding.repository_identifier,
            },
        )
        return self._to_response(binding)

    async def list_bindings(
        self,
        user_id: int,
        account_id: int,
    ) -> TerraformBindingListResponse:
        await self._get_owned_account(account_id, user_id)
        bindings = await self.binding_repo.list_by_account_id(account_id)
        responses = [self._to_response(b) for b in bindings]
        return TerraformBindingListResponse(bindings=responses, total=len(responses))

    async def get_binding(
        self,
        user_id: int,
        binding_id: int,
    ) -> TerraformBindingResponse:
        binding = await self._get_owned_binding(binding_id, user_id)
        return self._to_response(binding)

    async def update_binding(
        self,
        user_id: int,
        binding_id: int,
        body: TerraformBindingUpdate,
    ) -> TerraformBindingResponse:
        binding = await self._get_owned_binding(binding_id, user_id)
        data = body.model_dump(exclude_unset=True)
        if not data:
            return self._to_response(binding)

        was_enabled = binding.is_enabled
        updated = await self.binding_repo.update(binding.id, data)
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Terraform binding not found.")

        action = AuditAction.TERRAFORM_BINDING_UPDATED
        if was_enabled and updated.is_enabled is False:
            action = AuditAction.TERRAFORM_BINDING_DISABLED

        await self.audit_service.log(
            user_id=user_id,
            action=action,
            target_type="terraform_binding",
            target_id=updated.id,
            details={
                "aws_account_id": updated.aws_account_id,
                "name": updated.name,
                "is_enabled": updated.is_enabled,
                "updated_fields": sorted(data.keys()),
            },
        )
        return self._to_response(updated)
