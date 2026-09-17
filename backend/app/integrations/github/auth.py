"""GitHub App JWT and installation access tokens (never persisted)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from jose import jwt

from app.integrations.github.errors import GitHubError


@dataclass(frozen=True)
class GitHubAppCredentials:
    app_id: str
    private_key_pem: str


def create_app_jwt(credentials: GitHubAppCredentials) -> str:
    """Create a short-lived GitHub App JWT (RS256)."""
    if not credentials.app_id or not credentials.private_key_pem.strip():
        raise GitHubError("GitHub App is not configured.", code="github_not_configured")
    now = int(time.time())
    payload = {
        "iat": now - 60,
        "exp": now + 600,
        "iss": credentials.app_id,
    }
    try:
        return jwt.encode(payload, credentials.private_key_pem, algorithm="RS256")
    except Exception as exc:
        raise GitHubError(
            "Failed to create GitHub App JWT.",
            code="github_authentication_failed",
        ) from exc


@dataclass
class _CachedInstallationToken:
    token: str
    expires_at: int


class InstallationTokenCache:
    """In-memory, request-scoped installation token cache (not shared across processes)."""

    def __init__(self) -> None:
        self._tokens: dict[int, _CachedInstallationToken] = {}

    def get(self, installation_id: int) -> Optional[str]:
        entry = self._tokens.get(installation_id)
        if entry is None:
            return None
        if int(time.time()) >= entry.expires_at - 60:
            del self._tokens[installation_id]
            return None
        return entry.token

    def put(self, installation_id: int, token: str, expires_at: int) -> None:
        self._tokens[installation_id] = _CachedInstallationToken(token=token, expires_at=expires_at)
