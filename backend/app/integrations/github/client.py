"""
Read-only GitHub API client for GitHub App installations.

Only GET repository metadata/contents and POST installation access tokens.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.integrations.github.auth import (
    GitHubAppCredentials,
    InstallationTokenCache,
    create_app_jwt,
)
from app.integrations.github.errors import GitHubError
import base64

from app.integrations.github.paths import parse_repository_identifier
from app.services.execution.service import scrub_sensitive_data


class GitHubClient:
    """Injectable read-only GitHub REST client."""

    def __init__(
        self,
        *,
        api_base_url: str,
        credentials: Optional[GitHubAppCredentials],
        timeout_seconds: float = 30.0,
        token_cache: Optional[InstallationTokenCache] = None,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._api_base = api_base_url.rstrip("/")
        self._credentials = credentials
        self._timeout = timeout_seconds
        self._token_cache = token_cache or InstallationTokenCache()
        self._http_client = http_client

    async def _client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        return httpx.AsyncClient(
            base_url=self._api_base,
            timeout=self._timeout,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "CloudNova-Terraform-Source/1.0",
            },
        )

    async def close(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()

    def _require_credentials(self) -> GitHubAppCredentials:
        if self._credentials is None:
            raise GitHubError("GitHub App is not configured.", code="github_not_configured")
        return self._credentials

    async def _installation_token(self, installation_id: int) -> str:
        cached = self._token_cache.get(installation_id)
        if cached:
            return cached

        creds = self._require_credentials()
        app_jwt = create_app_jwt(creds)
        client = await self._client()
        url = f"/app/installations/{installation_id}/access_tokens"
        try:
            response = await client.post(url, headers={"Authorization": f"Bearer {app_jwt}"})
        except httpx.HTTPError as exc:
            raise GitHubError(
                "GitHub API is unavailable.",
                code="github_api_unavailable",
            ) from exc

        if response.status_code == 404:
            raise GitHubError(
                "GitHub installation not found.",
                code="github_installation_not_found",
                status_code=404,
            )
        if response.status_code == 401:
            raise GitHubError(
                "GitHub App authentication failed.",
                code="github_authentication_failed",
                status_code=401,
            )
        if response.status_code == 403:
            raise GitHubError(
                "GitHub installation access denied.",
                code="github_repository_access_denied",
                status_code=403,
            )
        if response.status_code == 429:
            raise GitHubError(
                "GitHub API rate limit exceeded.",
                code="github_rate_limited",
                status_code=429,
            )
        if response.status_code >= 400:
            raise GitHubError(
                "GitHub API request failed.",
                code="github_api_unavailable",
                status_code=response.status_code,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc

        token = payload.get("token")
        expires_at = payload.get("expires_at")
        if not token or not expires_at:
            raise GitHubError("Invalid GitHub token response.", code="github_invalid_response")

        from datetime import datetime, timezone

        if isinstance(expires_at, str):
            expires_ts = int(
                datetime.fromisoformat(expires_at.replace("Z", "+00:00")).timestamp()
            )
        else:
            expires_ts = int(expires_at)

        self._token_cache.put(installation_id, str(token), expires_ts)
        return str(token)

    def _map_http_error(self, response: httpx.Response) -> GitHubError:
        if response.status_code == 404:
            return GitHubError(
                "GitHub resource not found.",
                code="github_repository_not_found",
                status_code=404,
            )
        if response.status_code == 403:
            return GitHubError(
                "GitHub repository access denied.",
                code="github_repository_access_denied",
                status_code=403,
            )
        if response.status_code == 429:
            return GitHubError(
                "GitHub API rate limit exceeded.",
                code="github_rate_limited",
                status_code=429,
            )
        if response.status_code == 401:
            return GitHubError(
                "GitHub authentication failed.",
                code="github_authentication_failed",
                status_code=401,
            )
        return GitHubError(
            scrub_sensitive_data(f"GitHub API error (status {response.status_code})."),
            code="github_api_unavailable",
            status_code=response.status_code,
        )

    async def get_repository(self, repository_identifier: str, installation_id: int) -> Dict[str, Any]:
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}",
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            return response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc

    async def get_branch_sha(
        self,
        repository_identifier: str,
        branch: str,
        installation_id: int,
    ) -> str:
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/branches/{branch}",
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code == 404:
            raise GitHubError(
                f"Branch '{branch}' not found.",
                code="github_branch_not_found",
                status_code=404,
            )
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc
        commit = payload.get("commit") or {}
        return str(commit.get("sha") or "")

    async def get_commit_sha(
        self,
        repository_identifier: str,
        ref: str,
        installation_id: int,
    ) -> str:
        """Resolve a branch name or commit SHA to the commit object SHA."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/commits/{ref}",
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code == 404:
            raise GitHubError(
                "GitHub commit not found.",
                code="github_commit_not_found",
                status_code=404,
            )
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc
        return str(payload.get("sha") or "")

    async def get_commit_tree_sha(
        self,
        repository_identifier: str,
        ref: str,
        installation_id: int,
    ) -> str:
        """Return the git tree SHA for a branch name or commit ref."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/commits/{ref}",
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code == 404:
            raise GitHubError(
                "GitHub commit not found.",
                code="github_commit_not_found",
                status_code=404,
            )
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc
        commit = payload.get("commit") or {}
        tree = commit.get("tree") or {}
        tree_sha = str(tree.get("sha") or "")
        if not tree_sha:
            raise GitHubError("Commit tree missing in response.", code="github_invalid_response")
        return tree_sha

    async def list_tree_blobs(
        self,
        repository_identifier: str,
        tree_sha: str,
        installation_id: int,
        *,
        max_entries: int,
    ) -> List[Tuple[str, str]]:
        """Return (path, blob_sha) for blob entries in a recursive tree (bounded)."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/git/trees/{tree_sha}",
                params={"recursive": "1"},
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc

        if payload.get("truncated"):
            raise GitHubError(
                "Repository tree exceeds traversal limits.",
                code="github_api_unavailable",
            )

        entries: List[Tuple[str, str]] = []
        for item in payload.get("tree") or []:
            if item.get("type") != "blob":
                continue
            path = str(item.get("path") or "")
            sha = str(item.get("sha") or "")
            if path and sha:
                entries.append((path, sha))
            if len(entries) >= max_entries:
                raise GitHubError(
                    "Terraform source file limit exceeded.",
                    code="github_api_unavailable",
                )
        return entries

    async def get_blob_text(
        self,
        repository_identifier: str,
        blob_sha: str,
        installation_id: int,
        *,
        max_bytes: int,
    ) -> str:
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/git/blobs/{blob_sha}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github.raw",
                },
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code >= 400:
            raise self._map_http_error(response)
        content = response.content
        if len(content) > max_bytes:
            raise GitHubError(
                "Terraform source file exceeds size limit.",
                code="github_api_unavailable",
            )
        return content.decode("utf-8")

    # ------------------------------------------------------------------
    # Write operations (Phase 3B-2 — restricted to branch/file/PR only)
    # ------------------------------------------------------------------

    async def create_branch(
        self,
        repository_identifier: str,
        branch_name: str,
        from_sha: str,
        installation_id: int,
    ) -> None:
        """Create a branch ref. Silently succeeds if the branch already exists."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.post(
                f"/repos/{owner}/{repo}/git/refs",
                headers={"Authorization": f"Bearer {token}"},
                json={"ref": f"refs/heads/{branch_name}", "sha": from_sha},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc

        if response.status_code == 422:
            # Branch already exists — treat as idempotent success.
            return
        if response.status_code >= 400:
            raise GitHubError(
                scrub_sensitive_data(f"Branch creation failed (status {response.status_code})."),
                code="github_branch_creation_failed",
                status_code=response.status_code,
            )

    async def get_file_sha(
        self,
        repository_identifier: str,
        file_path: str,
        branch: str,
        installation_id: int,
    ) -> Optional[str]:
        """Return the blob SHA of a file on a given branch (None if not found)."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/contents/{file_path}",
                params={"ref": branch},
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc
        return payload.get("sha") or None

    async def create_or_update_file(
        self,
        repository_identifier: str,
        file_path: str,
        commit_message: str,
        content: str,
        branch: str,
        installation_id: int,
        *,
        current_sha: Optional[str] = None,
    ) -> str:
        """Create or update a single file. Returns the commit SHA."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()

        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        body: Dict[str, Any] = {
            "message": commit_message,
            "content": encoded,
            "branch": branch,
        }
        if current_sha:
            body["sha"] = current_sha

        try:
            response = await client.put(
                f"/repos/{owner}/{repo}/contents/{file_path}",
                headers={"Authorization": f"Bearer {token}"},
                json=body,
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc

        if response.status_code == 409:
            raise GitHubError(
                "Commit conflict — branch may have diverged.",
                code="github_conflict",
                status_code=409,
            )
        if response.status_code >= 400:
            raise GitHubError(
                scrub_sensitive_data(f"Commit failed (status {response.status_code})."),
                code="github_commit_failed",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc

        commit = payload.get("commit") or {}
        sha = str(commit.get("sha") or "")
        if not sha:
            raise GitHubError("Commit SHA missing in response.", code="github_commit_failed")
        return sha

    async def create_pull_request(
        self,
        repository_identifier: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str,
        installation_id: int,
    ) -> Tuple[int, str]:
        """Create a PR. Returns (pr_number, pr_html_url)."""
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.post(
                f"/repos/{owner}/{repo}/pulls",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "title": title,
                    "body": body,
                    "head": head_branch,
                    "base": base_branch,
                },
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc

        if response.status_code == 422:
            # Likely PR already exists for this head/base — surface cleanly.
            try:
                msg = response.json().get("message", "")
            except Exception:
                msg = ""
            raise GitHubError(
                scrub_sensitive_data(f"PR creation validation failed: {msg}"),
                code="github_pr_creation_failed",
                status_code=422,
            )
        if response.status_code >= 400:
            raise GitHubError(
                scrub_sensitive_data(f"PR creation failed (status {response.status_code})."),
                code="github_pr_creation_failed",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc

        pr_number = payload.get("number")
        html_url = str(payload.get("html_url") or "")
        if not pr_number:
            raise GitHubError("PR number missing in response.", code="github_pr_creation_failed")
        return int(pr_number), html_url

    async def get_pull_request(
        self,
        repository_identifier: str,
        pull_number: int,
        installation_id: int,
    ) -> Dict[str, Any]:
        """
        Return safe PR metadata for a known pull request number.

        Returned dict keys (subset): state, merged, merge_commit_sha,
        head.sha, base.ref, html_url, number.
        """
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        try:
            response = await client.get(
                f"/repos/{owner}/{repo}/pulls/{pull_number}",
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code == 404:
            raise GitHubError(
                "Pull request not found.",
                code="github_pr_not_found",
                status_code=404,
            )
        if response.status_code >= 400:
            raise self._map_http_error(response)
        try:
            payload = response.json()
        except ValueError as exc:
            raise GitHubError("Invalid GitHub API response.", code="github_invalid_response") from exc
        # Return only the safe subset needed for merge detection.
        head = payload.get("head") or {}
        base = payload.get("base") or {}
        return {
            "number": payload.get("number"),
            "state": str(payload.get("state") or ""),
            "merged": bool(payload.get("merged")),
            "merge_commit_sha": payload.get("merge_commit_sha") or None,
            "head_sha": str(head.get("sha") or ""),
            "base_ref": str(base.get("ref") or ""),
            "html_url": str(payload.get("html_url") or ""),
        }

    async def dispatch_workflow(
        self,
        repository_identifier: str,
        workflow_filename: str,
        *,
        ref: str,
        inputs: Dict[str, str],
        installation_id: int,
    ) -> None:
        """
        Trigger workflow_dispatch for a workflow file in the repository.

        ``ref`` must be a branch or tag name (not a raw commit SHA).
        """
        owner, repo = parse_repository_identifier(repository_identifier)
        token = await self._installation_token(installation_id)
        client = await self._client()
        workflow_id = workflow_filename.lstrip("/")
        try:
            response = await client.post(
                f"/repos/{owner}/{repo}/actions/workflows/{workflow_id}/dispatches",
                headers={"Authorization": f"Bearer {token}"},
                json={"ref": ref, "inputs": inputs},
            )
        except httpx.HTTPError as exc:
            raise GitHubError("GitHub API is unavailable.", code="github_api_unavailable") from exc
        if response.status_code == 204 or response.status_code == 200:
            return
        if response.status_code == 404:
            raise GitHubError(
                "Workflow not found in repository.",
                code="github_workflow_not_found",
                status_code=404,
            )
        raise self._map_http_error(response)
