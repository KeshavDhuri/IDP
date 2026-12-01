"""
Security and Cryptography Infrastructure.
Provides native bcrypt password hashing and JWT access token encoding/decoding.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
import bcrypt
import jwt
from jwt import PyJWTError

from app.core.config import ALLOWED_JWT_ALGORITHMS, get_settings
from app.core.exceptions import AuthenticationException

settings = get_settings()


def get_password_hash(password: str) -> str:
    """
    Hashes a plaintext password using bcrypt with a securely generated 12-round salt.
    """
    password_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a plaintext password against a stored bcrypt hash in constant time.
    """
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def create_access_token(
    subject: str,
    claims: Optional[Dict[str, Any]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Generates a cryptographically signed JWT access token.
    """
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    payload: Dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access_token",
    }
    if claims:
        payload.update(claims)

    encoded_jwt = jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    return encoded_jwt


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decodes and validates a JWT access token signature, algorithm, claims, and expiration.
    Raises AuthenticationException on malformed, non-access, or expired tokens.
    """
    algo = (settings.ALGORITHM or "HS256").strip().upper()
    if algo not in ALLOWED_JWT_ALGORITHMS:
        raise AuthenticationException(
            message="Unsupported authentication token algorithm",
            details={},
        )
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[algo],
            options={"require": ["exp", "sub"]},
        )
    except PyJWTError as exc:
        raise AuthenticationException(
            message="Invalid, expired, or malformed authentication token",
            details={},
        ) from exc

    if payload.get("type") != "access_token":
        raise AuthenticationException(
            message="Invalid authentication token type",
            details={},
        )
    return payload
