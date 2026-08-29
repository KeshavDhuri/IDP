"""
Authentication Pydantic Schemas.
Request and response schemas for user registration, login, and token generation.
"""
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


class UserRegisterRequest(BaseModel):
    """
    Request payload for registering a new user account.
    """
    email: EmailStr = Field(..., description="User's valid email address")
    password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="Strong password (minimum 8 characters)",
    )
    full_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="User's full name",
    )

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        """Normalizes email to lowercase and strips whitespace."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        """Ensures password is not just whitespace and meets minimum complexity."""
        if not value or len(value.strip()) < 8:
            raise ValueError("Password must be at least 8 characters long")
        return value

    @field_validator("full_name")
    @classmethod
    def sanitize_full_name(cls, value: Optional[str]) -> Optional[str]:
        """Strips excessive whitespace from full name."""
        if value is not None:
            cleaned = value.strip()
            return cleaned if cleaned else None
        return None


class UserLoginRequest(BaseModel):
    """
    Request payload for user authentication and token exchange.
    """
    email: EmailStr = Field(..., description="Registered email address")
    password: str = Field(..., description="Plaintext password for verification")

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class TokenResponse(BaseModel):
    """
    Response schema returning the issued JWT access token and expiration.
    """
    access_token: str = Field(..., description="Signed JWT Bearer access token")
    token_type: str = Field(default="bearer", description="Token type")
    expires_in: int = Field(..., description="Token validity duration in seconds")
