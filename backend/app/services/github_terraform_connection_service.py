"""Test read-only GitHub access for Terraform bindings."""
from __future__ import annotations

from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.github.errors import GitHubError
from app.models.enums import AuditAction
from app.repositories.terraform_binding_repository import TerraformBindingRepository
from app.schemas.terraform import GitHubConnectionTestResponse
from app.services.audit_service import AuditService
from app.services.terraform.github_terraform_source_provider import GitHubTerraformSourceProvider
from app.services.terraform.source_resolver import binding_uses_github_source
from app.services.terraform_binding_service import TerraformBindingService


class GitHubTerraformConnectionService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.binding_service = TerraformBindingService(session)
        self.binding_repo = TerraformBindingRepository(session)
        self.audit_service = AuditService(session)

    async def test_connection(
        self,
        user_id: int,
        binding_id: int,
    ) -> GitHubConnectionTestResponse:
        binding = await self.binding_service._get_owned_binding(binding_id, user_id)
        if not binding_uses_github_source(binding):
            return GitHubConnectionTestResponse(
                accessible=False,
                repository_identifier=binding.repository_identifier,
                default_branch=binding.default_branch,
                terraform_root_path=binding.terraform_root_path,
                installation_id=binding.github_installation_id,
                file_count=0,
                reason_code="github_not_configured",
                message="GitHub installation and repository must be configured on the binding.",
            )

        provider = GitHubTerraformSourceProvider()
        reason_code: Optional[str] = None
        message: Optional[str] = None
        file_count = 0
        accessible = False

        try:
            files = await provider.load_terraform_root_files(binding)
            file_count = len([f for f in files if f.relative_path.endswith(".tf")])
            accessible = file_count > 0
            if not accessible:
                reason_code = "terraform_root_not_found"
                message = "No Terraform .tf files found under terraform_root_path."
        except Exception as exc:
            from app.services.terraform.source_provider import TerraformSourceError

            if isinstance(exc, TerraformSourceError):
                reason_code = exc.code or "terraform_root_not_found"
                message = str(exc)
            elif isinstance(exc, GitHubError):
                reason_code = exc.code
                message = str(exc)
            else:
                reason_code = "github_api_unavailable"
                message = "GitHub connection test failed."

        await self.audit_service.log(
            user_id=user_id,
            action=AuditAction.GITHUB_REPOSITORY_CONNECTION_TESTED,
            target_type="terraform_binding",
            target_id=binding.id,
            details={
                "aws_account_id": binding.aws_account_id,
                "repository_identifier": binding.repository_identifier,
                "accessible": accessible,
                "file_count": file_count,
                "reason_code": reason_code,
            },
        )

        return GitHubConnectionTestResponse(
            accessible=accessible,
            repository_identifier=binding.repository_identifier,
            default_branch=binding.default_branch,
            terraform_root_path=binding.terraform_root_path,
            installation_id=binding.github_installation_id,
            file_count=file_count,
            reason_code=reason_code,
            message=message,
        )
