"""Resolve TerraformSourceProvider for a binding."""
from __future__ import annotations

from app.models.terraform_binding import TerraformBinding
from app.services.terraform.github_terraform_source_provider import GitHubTerraformSourceProvider
from app.services.terraform.source_provider import (
    LocalFilesystemTerraformSourceProvider,
    TerraformSourceProvider,
)


def resolve_terraform_source_provider(binding: TerraformBinding) -> TerraformSourceProvider:
    """Choose GitHub or local filesystem provider based on binding configuration."""
    if binding.github_installation_id and binding.repository_identifier:
        return GitHubTerraformSourceProvider()
    return LocalFilesystemTerraformSourceProvider()


def binding_uses_github_source(binding: TerraformBinding) -> bool:
    return bool(binding.github_installation_id and binding.repository_identifier)
