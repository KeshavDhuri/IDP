"""
Review Schemas.
Pydantic request and response schemas for human-in-the-loop document field reviews,
corrections, and approval workflows.
"""
from typing import Any, Optional
from pydantic import BaseModel, Field, model_validator


class UpdateFieldRequest(BaseModel):
    """
    Request schema for updating/correcting an extracted scalar or structured field.
    """
    field_value: Optional[str] = Field(
        default=None,
        description="The corrected or edited scalar value for the field",
    )
    structured_value: Optional[Any] = Field(
        default=None,
        description="Optional corrected JSON list/table structure for repeated records",
    )

    @model_validator(mode="after")
    def validate_at_least_one_value(self) -> "UpdateFieldRequest":
        has_scalar = self.field_value is not None and bool(self.field_value.strip())
        has_struct = self.structured_value is not None
        if not has_scalar and not has_struct:
            raise ValueError("Provide a non-empty field_value or structured_value.")
        return self
