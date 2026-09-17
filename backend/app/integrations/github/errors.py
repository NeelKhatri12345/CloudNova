"""GitHub integration errors (read-only Phase 3A)."""
from __future__ import annotations

from typing import Optional


class GitHubError(Exception):
    """Normalized GitHub API failure."""

    def __init__(self, message: str, *, code: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
