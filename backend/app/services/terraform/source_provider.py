"""
Terraform source retrieval abstraction.

Separates HCL source loading from change generation so GitHub can be added later.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from app.core.config import get_settings
from app.models.terraform_binding import TerraformBinding


class TerraformSourceError(Exception):
    """Raised when Terraform source configuration cannot be read."""

    def __init__(self, message: str, *, code: Optional[str] = None) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class TerraformSourceFile:
    """Ephemeral Terraform source file content."""

    relative_path: str
    content: str


_LOCK_BASENAME = ".terraform.lock.hcl"


class TerraformSourceProvider(ABC):
    """Load Terraform configuration sources for a binding."""

    @abstractmethod
    async def load_terraform_root_files(
        self,
        binding: TerraformBinding,
        *,
        git_ref: Optional[str] = None,
    ) -> List[TerraformSourceFile]:
        """Return .tf files and .terraform.lock.hcl under the binding Terraform root.

        git_ref: optional branch name or commit SHA (GitHub provider only).
        """

    async def load_tf_files(self, binding: TerraformBinding) -> List[TerraformSourceFile]:
        """Return .tf files available for the binding."""
        files = await self.load_terraform_root_files(binding)
        tf_files = [f for f in files if f.relative_path.endswith(".tf")]
        if not tf_files:
            raise TerraformSourceError(
                f"No .tf files found under Terraform source root for binding '{binding.name}'."
            )
        return tf_files


class LocalFilesystemTerraformSourceProvider(TerraformSourceProvider):
    """Read Terraform files from a local directory (dev/testing; no GitHub)."""

    def __init__(self, base_path: Optional[str] = None) -> None:
        self._base_path = base_path

    def _resolve_root(self, binding: TerraformBinding) -> Path:
        settings = get_settings()
        base = self._base_path or getattr(settings, "TERRAFORM_LOCAL_SOURCE_BASE", None)
        if not base:
            raise TerraformSourceError(
                "Terraform local source base path is not configured. "
                "Set TERRAFORM_LOCAL_SOURCE_BASE or provide a source provider override."
            )
        root = Path(base)
        if binding.terraform_root_path:
            root = root / binding.terraform_root_path
        if not root.is_dir():
            raise TerraformSourceError(
                f"Terraform source directory does not exist for binding '{binding.name}'."
            )
        return root

    async def load_terraform_root_files(
        self,
        binding: TerraformBinding,
        *,
        git_ref: Optional[str] = None,
    ) -> List[TerraformSourceFile]:
        root = self._resolve_root(binding)
        files: List[TerraformSourceFile] = []
        for path in sorted(root.rglob("*.tf")):
            if not path.is_file() or path.is_symlink():
                continue
            files.append(
                TerraformSourceFile(
                    relative_path=str(path.relative_to(root)).replace("\\", "/"),
                    content=path.read_text(encoding="utf-8"),
                )
            )
        lock_path = root / _LOCK_BASENAME
        if lock_path.is_file() and not lock_path.is_symlink():
            files.append(
                TerraformSourceFile(
                    relative_path=_LOCK_BASENAME,
                    content=lock_path.read_text(encoding="utf-8"),
                )
            )
        if not any(f.relative_path.endswith(".tf") for f in files):
            raise TerraformSourceError(
                f"No .tf files found under Terraform source root for binding '{binding.name}'."
            )
        return files
