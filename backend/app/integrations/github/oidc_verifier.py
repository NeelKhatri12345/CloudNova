"""
GitHub Actions OIDC token verifier.

GitHub Actions can request a short-lived OIDC ID token signed by GitHub's key pair.
CloudNova verifies this token to authenticate apply-result callbacks from GitHub
Actions workflows — no static secrets, no stored credentials.

Token flow:
  GitHub Actions → requests OIDC ID token (audience = cloudnova-terraform-apply)
  → POSTs to CloudNova with Authorization: Bearer <id_token>
  → CloudNova verifies signature via GitHub JWKS
  → CloudNova validates claims: iss, aud, repository, sha, workflow_ref
  → Authorized iff all claims match the trusted DB state

Reference:
  https://docs.github.com/en/actions/deployment/security-hardening-your-deployments/about-security-hardening-with-openid-connect
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx
from jose import JWTError, jwt

from app.integrations.github.errors import GitHubError

_GITHUB_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
_GITHUB_JWKS_URL = "https://token.actions.githubusercontent.com/.well-known/jwks"

# Audience expected in all GitHub OIDC tokens issued for CloudNova apply callbacks.
# GitHub Actions workflow must request the token with this audience:
#   id_token: write
#   run: echo "TOKEN=$(gh api --method POST /repos/.../actions/oidc/token -f audience=cloudnova-terraform-apply)"
CLOUDNOVA_OIDC_AUDIENCE = "cloudnova-terraform-apply"


@dataclass(frozen=True)
class GitHubOidcClaims:
    """
    Verified, trusted claims from a GitHub OIDC token.

    These values come directly from the verified JWT — they are NOT
    caller-supplied and cannot be forged without GitHub's private key.
    """

    repository: str           # "owner/repo"
    workflow_ref: str         # "owner/repo/.github/workflows/name.yml@refs/heads/branch"
    sha: str                  # exact commit SHA that triggered the workflow
    actor: str                # GitHub username that triggered the workflow
    run_id: str               # GitHub Actions run ID (string)
    runner_environment: Optional[str]  # "github-hosted" | "self-hosted" | None
    sub: str                  # full subject claim
    event_name: Optional[str] = None  # e.g. workflow_dispatch
    environment: Optional[str] = None  # job environment name when configured


class GitHubOidcVerifier:
    """
    Verify GitHub Actions OIDC tokens.

    Fetches the GitHub JWKS on first use and caches keys for
    ``cache_ttl_seconds`` (default 300 s / 5 min).

    Safe to share across requests; not safe to share across processes.
    """

    def __init__(
        self,
        *,
        audience: str = CLOUDNOVA_OIDC_AUDIENCE,
        issuer: str = _GITHUB_OIDC_ISSUER,
        jwks_url: str = _GITHUB_JWKS_URL,
        cache_ttl_seconds: int = 300,
        http_client: Optional[httpx.AsyncClient] = None,
        # For testing: inject a pre-built JWKS dict to skip HTTP entirely.
        jwks_override: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._audience = audience
        self._issuer = issuer
        self._jwks_url = jwks_url
        self._cache_ttl = cache_ttl_seconds
        self._http_client = http_client
        self._jwks_override = jwks_override

        self._cached_jwks: Optional[Dict[str, Any]] = None
        self._cached_at: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def verify(self, id_token: str) -> GitHubOidcClaims:
        """
        Verify ``id_token`` and return trusted claims.

        Raises ``GitHubError`` with:
          - code="oidc_token_invalid"   — signature/claims mismatch
          - code="oidc_jwks_unavailable" — cannot fetch GitHub JWKS
          - code="oidc_token_expired"   — token has expired
        """
        jwks = await self._get_jwks()

        # Decode without verification first to extract the key ID (kid).
        try:
            unverified_header = jwt.get_unverified_header(id_token)
        except JWTError as exc:
            raise GitHubError(
                "OIDC token header is malformed.", code="oidc_token_invalid"
            ) from exc

        kid = unverified_header.get("kid")
        key = self._find_key(jwks, kid)

        # Decode and verify: signature, expiry, iss, aud.
        try:
            claims: Dict[str, Any] = jwt.decode(
                id_token,
                key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"verify_exp": True, "verify_iat": True},
            )
        except JWTError as exc:
            err_str = str(exc).lower()
            if "expired" in err_str:
                raise GitHubError(
                    "OIDC token has expired.", code="oidc_token_expired"
                ) from exc
            raise GitHubError(
                f"OIDC token verification failed: {exc}", code="oidc_token_invalid"
            ) from exc

        # Extract required claims.
        repository = claims.get("repository")
        workflow_ref = claims.get("workflow_ref") or claims.get("workflow")
        sha = claims.get("sha")
        actor = claims.get("actor") or claims.get("actor_id", "")
        run_id = str(claims.get("run_id", ""))
        sub = claims.get("sub", "")
        runner_environment = claims.get("runner_environment")
        event_name = claims.get("event_name")
        environment = claims.get("environment")

        for field_name, field_value in [
            ("repository", repository),
            ("sha", sha),
            ("sub", sub),
        ]:
            if not field_value:
                raise GitHubError(
                    f"OIDC token is missing required claim '{field_name}'.",
                    code="oidc_token_invalid",
                )

        return GitHubOidcClaims(
            repository=repository,
            workflow_ref=workflow_ref or "",
            sha=sha,
            actor=str(actor),
            run_id=run_id,
            runner_environment=runner_environment,
            sub=sub,
            event_name=str(event_name) if event_name else None,
            environment=str(environment) if environment else None,
        )

    # ------------------------------------------------------------------
    # Claim validation helpers (called by IacRemediationApplyService)
    # ------------------------------------------------------------------

    @staticmethod
    def assert_repository(claims: GitHubOidcClaims, expected_repository: str) -> None:
        """Raise GitHubError if the token's repository claim doesn't match."""
        if claims.repository != expected_repository:
            raise GitHubError(
                "OIDC token repository claim does not match the remediation run.",
                code="oidc_repository_mismatch",
            )

    @staticmethod
    def assert_commit_sha(claims: GitHubOidcClaims, expected_sha: str) -> None:
        """Raise GitHubError if the token's sha claim doesn't match."""
        if claims.sha != expected_sha:
            raise GitHubError(
                "OIDC token commit SHA does not match the merged commit SHA for this run.",
                code="oidc_sha_mismatch",
            )

    @staticmethod
    def assert_workflow_is_cloudnova(
        claims: GitHubOidcClaims,
        expected_workflow_filename: str = "cloudnova-remediation-apply.yml",
    ) -> None:
        """
        Raise GitHubError if the token's workflow_ref doesn't reference the
        expected CloudNova apply workflow.

        This prevents arbitrary workflows in the same repository from calling
        back to CloudNova's apply-result endpoint.
        """
        if expected_workflow_filename not in claims.workflow_ref:
            raise GitHubError(
                (
                    f"OIDC token workflow_ref '{claims.workflow_ref}' does not reference "
                    f"the expected CloudNova workflow '{expected_workflow_filename}'."
                ),
                code="oidc_workflow_mismatch",
            )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _get_jwks(self) -> Dict[str, Any]:
        if self._jwks_override is not None:
            return self._jwks_override

        now = time.monotonic()
        if self._cached_jwks is not None and (now - self._cached_at) < self._cache_ttl:
            return self._cached_jwks

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(self._jwks_url)
            response.raise_for_status()
            self._cached_jwks = response.json()
            self._cached_at = now
            return self._cached_jwks
        except Exception as exc:
            raise GitHubError(
                "Could not fetch GitHub OIDC JWKS endpoint.",
                code="oidc_jwks_unavailable",
            ) from exc

    @staticmethod
    def _find_key(jwks: Dict[str, Any], kid: Optional[str]) -> Dict[str, Any]:
        keys: List[Dict[str, Any]] = jwks.get("keys", [])
        if not keys:
            raise GitHubError(
                "GitHub JWKS response contains no keys.", code="oidc_jwks_unavailable"
            )
        if kid:
            matching = [k for k in keys if k.get("kid") == kid]
            if matching:
                return matching[0]
        # Fall back to first key if kid not found.
        return keys[0]
