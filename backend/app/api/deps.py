"""
FastAPI Request Dependencies.
Provides authentication dependencies and database session injection.
"""
from typing import Optional
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.core.exceptions import AuthenticationException
from app.database.session import get_db
from app.models.user import User

settings = get_settings()

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login",
    auto_error=False,
)


def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    Extracts the Bearer token from the Authorization header, verifies JWT validity,
    and loads the corresponding active User entity from MySQL.
    """
    if not token:
        raise AuthenticationException(
            message="Authentication credentials were not provided",
            details={"scheme": "Bearer"},
        )

    payload = decode_access_token(token)
    user_id_str: Optional[str] = payload.get("sub")
    if not user_id_str:
        raise AuthenticationException(
            message="Invalid authentication token payload",
            details={"missing_claim": "sub"},
        )

    try:
        user_id = int(user_id_str)
    except (ValueError, TypeError) as exc:
        raise AuthenticationException(
            message="Invalid user identifier in token",
            details={"sub": user_id_str},
        ) from exc

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise AuthenticationException(
            message="User associated with this token was not found",
            details={"user_id": user_id},
        )

    if not user.is_active:
        raise AuthenticationException(
            message="User account is deactivated",
            details={"user_id": user.id},
        )

    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    Convenience dependency ensuring the current user is active.
    """
    return current_user
