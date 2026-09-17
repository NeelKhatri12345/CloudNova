"""Read-only Terraform source from GitHub repositories."""
from __future__ import annotations

from typing import List, Optional

from app.core.config import get_settings
from app.integrations.github.auth import GitHubAppCredentials
from app.integrations.github.client import GitHubClient
from app.integrations.github.errors import GitHubError
from app.integrations.github.paths import (
    normalize_repo_relative_path,
    normalize_terraform_root,
    path_within_root,
    parse_repository_identifier,
)
from app.models.terraform_binding import TerraformBinding
from app.services.terraform.source_provider import (
    TerraformSourceError,
    TerraformSourceFile,
    TerraformSourceProvider,
)

_LOCK_FILE = ".terraform.lock.hcl"


def _is_terraform_source_path(repo_relative_path: str, root_prefix: str) -> bool:
    if not path_within_root(repo_relative_path, root_prefix):
        return False
    rel = repo_relative_path
    if root_prefix:
        if rel == root_prefix:
            return False
        rel = rel[len(root_prefix) + 1 :] if rel.startswith(root_prefix + "/") else rel
    name = rel.split("/")[-1]
    if name == _LOCK_FILE:
        return True
    return name.endswith(".tf")


def _to_binding_relative_path(repo_path: str, root_prefix: str) -> str:
    root_prefix = normalize_terraform_root(root_prefix)
    repo_path = normalize_repo_relative_path(repo_path)
    if not root_prefix:
        return repo_path
    if repo_path == root_prefix:
        return _LOCK_FILE if repo_path.endswith(_LOCK_FILE) else ""
    if repo_path.startswith(root_prefix + "/"):
        return repo_path[len(root_prefix) + 1 :]
    return repo_path


class GitHubTerraformSourceProvider(TerraformSourceProvider):
    """Load Terraform sources from a GitHub repo via installation-scoped read access."""

    def __init__(self, client: Optional[GitHubClient] = None) -> None:
        self._client_override = client

    def _build_client(self) -> GitHubClient:
        if self._client_override is not None:
            return self._client_override
        settings = get_settings()
        creds: Optional[GitHubAppCredentials] = None
        if settings.GITHUB_APP_ID and settings.GITHUB_APP_PRIVATE_KEY:
            key = settings.GITHUB_APP_PRIVATE_KEY.get_secret_value()
            key = key.replace("\\n", "\n")
            creds = GitHubAppCredentials(
                app_id=str(settings.GITHUB_APP_ID),
                private_key_pem=key,
            )
        return GitHubClient(
            api_base_url=settings.GITHUB_API_BASE_URL,
            credentials=creds,
            timeout_seconds=float(settings.GITHUB_HTTP_TIMEOUT_SECONDS),
        )

    def _validate_binding(self, binding: TerraformBinding) -> None:
        if not binding.github_installation_id:
            raise TerraformSourceError("GitHub installation is not configured for this binding.")
        if not binding.repository_identifier:
            raise TerraformSourceError("Repository identifier is required for GitHub source.")
        parse_repository_identifier(binding.repository_identifier)

    async def load_terraform_root_files(
        self,
        binding: TerraformBinding,
        *,
        git_ref: Optional[str] = None,
    ) -> List[TerraformSourceFile]:
        self._validate_binding(binding)
        settings = get_settings()
        root_prefix = normalize_terraform_root(binding.terraform_root_path)
        ref = (git_ref or (binding.default_branch or "main")).strip()
        if not ref:
            raise TerraformSourceError("git ref must be configured.")

        client = self._build_client()
        try:
            await client.get_repository(
                binding.repository_identifier,
                int(binding.github_installation_id),
            )
            tree_sha = await client.get_commit_tree_sha(
                binding.repository_identifier,
                ref,
                int(binding.github_installation_id),
            )
            if not tree_sha:
                raise TerraformSourceError("Could not resolve commit tree.")

            blobs = await client.list_tree_blobs(
                binding.repository_identifier,
                tree_sha,
                int(binding.github_installation_id),
                max_entries=settings.GITHUB_SOURCE_MAX_TREE_ENTRIES,
            )

            selected: List[tuple[str, str]] = []
            for repo_path, blob_sha in blobs:
                if _is_terraform_source_path(repo_path, root_prefix):
                    rel = _to_binding_relative_path(repo_path, root_prefix)
                    if rel:
                        selected.append((rel, blob_sha))

            if not selected:
                raise TerraformSourceError(
                    "No Terraform files found under configured terraform_root_path."
                )

            files: List[TerraformSourceFile] = []
            for rel, blob_sha in sorted(selected, key=lambda x: x[0]):
                content = await client.get_blob_text(
                    binding.repository_identifier,
                    blob_sha,
                    int(binding.github_installation_id),
                    max_bytes=settings.GITHUB_SOURCE_MAX_FILE_BYTES,
                )
                files.append(TerraformSourceFile(relative_path=rel, content=content))
            return files
        except GitHubError as exc:
            raise TerraformSourceError(str(exc), code=exc.code) from exc
        finally:
            if self._client_override is None:
                await client.close()
