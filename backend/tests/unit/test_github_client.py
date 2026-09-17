"""GitHub read-only client tests (mocked HTTP)."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.integrations.github.auth import GitHubAppCredentials
from app.integrations.github.client import GitHubClient
from app.integrations.github.errors import GitHubError
from tests.unit.test_github_auth import _generate_test_key


@pytest.fixture
def client() -> GitHubClient:
    http = MagicMock(spec=httpx.AsyncClient)
    http.is_closed = False
    return GitHubClient(
        api_base_url="https://api.github.com",
        credentials=GitHubAppCredentials(app_id="1", private_key_pem=_generate_test_key()),
        http_client=http,
    )


@pytest.mark.asyncio
async def test_installation_not_found(client: GitHubClient):
    http = client._http_client
    http.post = AsyncMock(
        return_value=httpx.Response(404, json={"message": "Not Found"}),
    )
    with pytest.raises(GitHubError) as exc:
        await client._installation_token(999)
    assert exc.value.code == "github_installation_not_found"


@pytest.mark.asyncio
async def test_rate_limited(client: GitHubClient):
    http = client._http_client
    http.post = AsyncMock(
        return_value=httpx.Response(429, json={"message": "rate limit"}),
    )
    with pytest.raises(GitHubError) as exc:
        await client._installation_token(1)
    assert exc.value.code == "github_rate_limited"


@pytest.mark.asyncio
async def test_get_repository_maps_403(client: GitHubClient, monkeypatch):
    async def fake_token(_installation_id: int) -> str:
        return "ghs_testtoken"

    monkeypatch.setattr(client, "_installation_token", fake_token)
    http = client._http_client
    http.get = AsyncMock(
        return_value=httpx.Response(403, json={"message": "Forbidden"}),
    )
    with pytest.raises(GitHubError) as exc:
        await client.get_repository("org/repo", 1)
    assert exc.value.code == "github_repository_access_denied"
    assert "ghs_testtoken" not in str(exc.value)
