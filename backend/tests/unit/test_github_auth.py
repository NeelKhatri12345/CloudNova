"""GitHub App JWT tests."""
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.integrations.github.auth import GitHubAppCredentials, create_app_jwt
from app.integrations.github.errors import GitHubError


def _generate_test_key() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_create_app_jwt():
    pem = _generate_test_key()
    token = create_app_jwt(GitHubAppCredentials(app_id="12345", private_key_pem=pem))
    assert isinstance(token, str)
    assert len(token.split(".")) == 3


def test_create_app_jwt_not_configured():
    with pytest.raises(GitHubError) as exc:
        create_app_jwt(GitHubAppCredentials(app_id="", private_key_pem=""))
    assert exc.value.code == "github_not_configured"
