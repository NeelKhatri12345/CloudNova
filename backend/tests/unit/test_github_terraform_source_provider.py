"""GitHub Terraform source provider tests."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.integrations.github.errors import GitHubError
from app.services.terraform.generators.ebs_gp2_to_gp3 import generate_ebs_gp2_to_gp3_change
from app.services.terraform.github_terraform_source_provider import GitHubTerraformSourceProvider
from app.services.terraform.source_provider import TerraformSourceFile


def _binding(**kwargs):
    b = MagicMock()
    b.name = "primary"
    b.repository_identifier = "org/infra"
    b.github_installation_id = 42
    b.default_branch = "main"
    b.terraform_root_path = "terraform"
    for k, v in kwargs.items():
        setattr(b, k, v)
    return b


@pytest.mark.asyncio
async def test_load_tf_files_preserves_paths():
    mock_client = MagicMock()
    mock_client.get_repository = AsyncMock(return_value={"full_name": "org/infra"})
    mock_client.get_commit_tree_sha = AsyncMock(return_value="abc123")
    mock_client.list_tree_blobs = AsyncMock(
        return_value=[
            ("terraform/main.tf", "sha1"),
            ("terraform/modules/storage/ebs.tf", "sha2"),
            ("terraform/.terraform.lock.hcl", "sha3"),
            ("README.md", "sha4"),
        ],
    )
    mock_client.get_blob_text = AsyncMock(
        side_effect=lambda _repo, sha, _inst, **_: {
            "sha1": 'resource "aws_ebs_volume" "example" { type = "gp2" size = 20 }',
            "sha2": 'resource "aws_ebs_volume" "data" { type = "gp2" }',
            "sha3": "# lock",
        }[sha],
    )
    mock_client.close = AsyncMock()

    provider = GitHubTerraformSourceProvider(client=mock_client)
    files = await provider.load_terraform_root_files(_binding())
    paths = {f.relative_path for f in files}
    assert "main.tf" in paths
    assert "modules/storage/ebs.tf" in paths
    assert ".terraform.lock.hcl" in paths
    assert "README.md" not in paths

    tf_only = await provider.load_tf_files(_binding())
    assert all(f.relative_path.endswith(".tf") for f in tf_only)


@pytest.mark.asyncio
async def test_github_error_maps_to_source_error():
    mock_client = MagicMock()
    mock_client.get_repository = AsyncMock(side_effect=GitHubError("denied", code="github_repository_access_denied"))
    mock_client.close = AsyncMock()
    provider = GitHubTerraformSourceProvider(client=mock_client)
    with pytest.raises(Exception) as exc:
        await provider.load_tf_files(_binding())
    assert getattr(exc.value, "code", None) == "github_repository_access_denied"


def test_phase2a_consumes_github_output():
    files = [
        TerraformSourceFile(
            relative_path="volume_gp2.tf",
            content='resource "aws_ebs_volume" "example" {\n  type = "gp2"\n}\n',
        )
    ]
    result = generate_ebs_gp2_to_gp3_change(
        terraform_address="aws_ebs_volume.example",
        source_files=files,
    )
    assert result["change_type"] == "attribute_update"
