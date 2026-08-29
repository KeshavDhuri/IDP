"""
User Domain Schemas.
Safe representation of user objects strictly excluding sensitive fields like passwords.
"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserResponse(BaseModel):
    """
    Public user entity response schema.
    Guarantees no sensitive authentication data is ever leaked.
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique user identifier")
    email: EmailStr = Field(..., description="User's email address")
    full_name: Optional[str] = Field(default=None, description="User's full name")
    is_active: bool = Field(..., description="Whether the user account is active")
    created_at: datetime = Field(..., description="Account creation timestamp")
    updated_at: datetime = Field(..., description="Last account update timestamp")
