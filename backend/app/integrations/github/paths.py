"""Repository path normalization and traversal checks."""
from __future__ import annotations

import re
from typing import Tuple

from app.integrations.github.errors import GitHubError

_TRAVERSAL = re.compile(r"(^|/)\.\.(/|$)|^\./|/\./|//")
_ABS_PATH = re.compile(r"^[A-Za-z]:[/\\]|^/")


def parse_repository_identifier(repository_identifier: str) -> Tuple[str, str]:
    value = (repository_identifier or "").strip()
    if "/" not in value or value.count("/") != 1:
        raise GitHubError(
            "Repository identifier must be in owner/repository form.",
            code="github_invalid_response",
        )
    owner, repo = value.split("/", 1)
    owner, repo = owner.strip(), repo.strip()
    if not owner or not repo:
        raise GitHubError(
            "Repository identifier must be in owner/repository form.",
            code="github_invalid_response",
        )
    return owner, repo


def normalize_terraform_root(terraform_root_path: str) -> str:
    raw = (terraform_root_path or "").strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    raw = raw.strip("/")
    if _ABS_PATH.match(terraform_root_path or ""):
        raise GitHubError("Terraform root path must be repository-relative.", code="github_path_not_found")
    if _TRAVERSAL.search(raw):
        raise GitHubError("Terraform root path traversal is not allowed.", code="github_path_not_found")
    return raw


def normalize_repo_relative_path(path: str) -> str:
    normalized = (path or "").strip().replace("\\", "/").strip("/")
    if not normalized:
        raise GitHubError("Path must not be empty.", code="github_path_not_found")
    if _ABS_PATH.match(path or ""):
        raise GitHubError("Absolute paths are not allowed.", code="github_path_not_found")
    if _TRAVERSAL.search(normalized):
        raise GitHubError("Path traversal is not allowed.", code="github_path_not_found")
    return normalized


def make_remediation_branch_name(approval_id: int, rule_id: str) -> str:
    """Deterministic, sanitized remediation branch name."""
    safe_rule = re.sub(r"[^a-zA-Z0-9_.-]", "-", rule_id)[:48]
    return f"cloudnova/remediate/{approval_id}-{safe_rule}"


def validate_branch_name(name: str) -> None:
    """Reject unsafe branch names."""
    if not name:
        raise GitHubError("Branch name must not be empty.", code="github_branch_creation_failed")
    if _TRAVERSAL.search(name.replace("\\", "/")):
        raise GitHubError("Unsafe branch name rejected.", code="github_branch_creation_failed")
    if ".." in name:
        raise GitHubError("Unsafe branch name rejected.", code="github_branch_creation_failed")


def build_repo_file_path(terraform_root_path: str, source_file_relative_path: str) -> str:
    """Build the full repository-relative path for a Terraform source file."""
    root = normalize_terraform_root(terraform_root_path)
    rel = normalize_repo_relative_path(source_file_relative_path)
    if root:
        return f"{root}/{rel}"
    return rel


def path_within_root(repo_path: str, root_prefix: str) -> bool:
    """Return True if repo_path is root_prefix or under it."""
    repo_path = normalize_repo_relative_path(repo_path) if repo_path else ""
    root_prefix = normalize_terraform_root(root_prefix) if root_prefix else ""
    if not root_prefix:
        return True
    return repo_path == root_prefix or repo_path.startswith(root_prefix + "/")
