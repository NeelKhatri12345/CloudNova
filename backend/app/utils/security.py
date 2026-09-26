"""
JWT and password security utilities.
"""

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, Optional
from uuid import uuid4

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class TokenType(str, Enum):
    ACCESS = "access"
    REFRESH = "refresh"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception as exc:
        logger.error("Password verification error: %s", exc)
        return False


def _encode_token(payload: Dict[str, Any]) -> str:
    settings = get_settings()
    return jwt.encode(
        payload,
        settings.get_secret_key(),
        algorithm=settings.ALGORITHM,
    )


def create_access_token(subject: str, *, expires_delta: Optional[timedelta] = None) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {
        "sub": subject,
        "exp": expire,
        "type": TokenType.ACCESS.value,
    }
    return _encode_token(payload)


def create_refresh_token(subject: str, *, expires_delta: Optional[timedelta] = None) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    payload = {
        "sub": subject,
        "exp": expire,
        "type": TokenType.REFRESH.value,
        "jti": uuid4().hex,
    }
    return _encode_token(payload)


def decode_token(token: str, *, expected_type: TokenType) -> Optional[Dict[str, Any]]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.get_secret_key(),
            algorithms=[settings.ALGORITHM],
        )
    except JWTError as exc:
        logger.debug("Token decode error: %s", exc)
        return None

    token_type = payload.get("type")
    if token_type != expected_type.value:
        logger.debug("Unexpected token type: %s", token_type)
        return None

    if payload.get("sub") is None:
        return None

    return payload


def create_token_pair(user_id: int) -> Dict[str, str]:
    subject = str(user_id)
    return {
        "access_token": create_access_token(subject),
        "refresh_token": create_refresh_token(subject),
        "token_type": "bearer",
    }
