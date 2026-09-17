"""Path safety for GitHub Terraform source."""
import pytest

from app.integrations.github.errors import GitHubError
from app.integrations.github.paths import (
    normalize_repo_relative_path,
    normalize_terraform_root,
    parse_repository_identifier,
    path_within_root,
)


def test_parse_repository_identifier():
    assert parse_repository_identifier("org/repo") == ("org", "repo")


def test_parse_repository_identifier_invalid():
    with pytest.raises(GitHubError):
        parse_repository_identifier("invalid")


def test_normalize_root_rejects_traversal():
    with pytest.raises(GitHubError):
        normalize_terraform_root("../secrets")


def test_normalize_relative_path_rejects_absolute():
    with pytest.raises(GitHubError):
        normalize_repo_relative_path("/etc/passwd")


def test_path_within_root():
    assert path_within_root("infra/main.tf", "infra")
    assert not path_within_root("other/main.tf", "infra")
