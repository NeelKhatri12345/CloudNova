"""
Temporary isolated Terraform workspace for plan validation.

Copies ephemeral source into a temp directory; never modifies customer source roots.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, List, Optional

from app.services.terraform.source_provider import TerraformSourceFile, TerraformSourceError

_UNSAFE_REL_PATH = re.compile(r"(^|/)\.\.(/|$)|^/")


def validate_relative_terraform_path(relative_path: str) -> None:
    """Reject path traversal and absolute paths in Terraform relative paths."""
    normalized = relative_path.replace("\\", "/")
    if _UNSAFE_REL_PATH.search(normalized):
        raise TerraformSourceError("Unsafe Terraform source path rejected.")


def build_workspace_file_map(
    source_files: List[TerraformSourceFile],
    *,
    patched_relative_path: Optional[str] = None,
    patched_content: Optional[str] = None,
) -> Dict[str, str]:
    """Build a relative-path -> content map for the temporary workspace."""
    files: Dict[str, str] = {}
    for item in source_files:
        validate_relative_terraform_path(item.relative_path)
        files[item.relative_path] = item.content

    if patched_relative_path is not None and patched_content is not None:
        validate_relative_terraform_path(patched_relative_path)
        files[patched_relative_path] = patched_content

    return files


@contextmanager
def temporary_terraform_workspace(
    files: Dict[str, str],
    *,
    extra_root_files: Optional[Dict[str, str]] = None,
) -> Iterator[Path]:
    """
    Create a temp workspace, write files, yield path, then delete.

    File contents are written directly (no symlinks).
    """
    tmp = tempfile.TemporaryDirectory(prefix="cloudnova-tf-plan-")
    root = Path(tmp.name)
    try:
        merged = dict(files)
        if extra_root_files:
            for rel, content in extra_root_files.items():
                validate_relative_terraform_path(rel)
                merged[rel] = content

        for rel, content in merged.items():
            validate_relative_terraform_path(rel)
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        yield root
    finally:
        tmp.cleanup()


def copy_supplementary_files_from_disk(
    source_root: Path,
    workspace_root: Path,
    patterns: tuple[str, ...] = (
        ".terraform.lock.hcl",
        "terraform.tfvars",
        "terraform.tfvars.json",
    ),
) -> None:
    """
    Copy lock/var files from a resolved source root into the workspace.

    Skips symlinks. Paths must stay under source_root.
    """
    if not source_root.is_dir():
        return

    for pattern in patterns:
        for path in source_root.rglob(pattern):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(source_root)
            if any(part == ".." for part in rel.parts):
                continue
            dest = workspace_root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
