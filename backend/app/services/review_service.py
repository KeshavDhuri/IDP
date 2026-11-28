"""
Document Review and Human-in-the-Loop Service.
Handles structured field editing, validation, reviewer approvals, and audit logging.
"""
import re
import json
import logging
from typing import Any, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ResourceNotFoundError,
    ValidationException,
    AppException,
)
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.processors.extraction import mask_sensitive_identifier, parse_amount, parse_date_iso
from app.services.workflow_service import workflow_service

logger = logging.getLogger("idp.services.review")


class ReviewService:
    """
    Coordinates human-in-the-loop field edits, approvals, validation checks, and audit trails.
    """

    def validate_field_value(self, field_name: str, value: str) -> Tuple[bool, str]:
        """
        Validates user-submitted or corrected field values against domain validation rules.
        """
        val = value.strip()
        if not val:
            return False, "Field value cannot be empty."

        if field_name == "email":
            is_valid = bool(re.match(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$", val))
            return is_valid, "Valid email format." if is_valid else "Invalid email address format."

        elif field_name == "phone":
            digits_only = re.sub(r"\D", "", val)
            is_valid = 10 <= len(digits_only) <= 15
            return is_valid, "Valid phone number digit count." if is_valid else "Phone number must contain between 10 and 15 digits."

        elif field_name == "cgpa":
            try:
                score = float(val)
                is_valid = 0.0 <= score <= 10.0
                return is_valid, f"Valid CGPA score ({score}/10)." if is_valid else f"CGPA score {score} is out of valid range (0.0 to 10.0)."
            except ValueError:
                return False, "CGPA must be a valid decimal number."

        elif field_name == "percentage":
            try:
                score = float(val.rstrip("%").strip())
                is_valid = 0.0 <= score <= 100.0
                return is_valid, f"Valid percentage ({score}%)." if is_valid else f"Percentage {score} is out of valid range (0.0 to 100.0)."
            except ValueError:
                return False, "Percentage must be a valid numeric score."

        elif field_name == "graduation_year":
            try:
                year = int(val)
                is_valid = 1970 <= year <= 2035
                return is_valid, f"Valid graduation year ({year})." if is_valid else f"Year {year} is out of realistic calendar bounds (1970-2035)."
            except ValueError:
                return False, "Graduation year must be a 4-digit integer."

        elif field_name in {"linkedin_url", "github_url"}:
            is_valid = val.startswith("http://") or val.startswith("https://") or "linkedin.com" in val or "github.com" in val
            return is_valid, "Valid profile URL." if is_valid else "Invalid URL format."

        elif field_name == "full_name":
            words = val.split()
            is_valid = len(words) >= 2 and not any(char.isdigit() for char in val)
            return is_valid, "Valid full name format." if is_valid else "Full name should contain at least two words and no digits."

        elif field_name in {
            "subtotal", "tax_amount", "discount", "total_amount",
            "opening_balance", "closing_balance", "total_credits", "total_debits", "contract_value",
        }:
            parsed_amt = parse_amount(val)
            is_valid = parsed_amt is not None and parsed_amt >= 0
            return (
                is_valid,
                f"Valid numeric amount ({parsed_amt:.2f})." if is_valid else "Amount must be a valid non-negative number.",
            )

        elif field_name in {
            "invoice_date", "due_date", "transaction_date", "date_of_birth",
            "issue_date", "expiry_date", "effective_date", "execution_date",
        }:
            parsed_dt = parse_date_iso(val)
            is_valid = parsed_dt is not None
            return (
                is_valid,
                f"Valid date ({parsed_dt.isoformat()})." if is_valid else "Invalid date format (expected YYYY-MM-DD or DD/MM/YYYY).",
            )

        # Default for other fields (degree, institution, skills, specialization, location, dates)
        return True, "Value accepted by reviewer."

    def update_field(
        self,
        db: Session,
        document_id: int,
        field_id: int,
        user_id: int,
        new_value: Optional[str] = None,
        structured_value: Optional[Any] = None,
    ) -> ExtractedField:
        """
        Updates an extracted scalar or structured field value, marks it as edited,
        validates the new value, preserves original extraction evidence, and records an audit log.
        """
        # 1. Verify document ownership
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Field update rejected: doc_id=%d not found or unauthorized for user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        # 2. Retrieve extracted field belonging to document's extraction
        field = (
            db.query(ExtractedField)
            .join(DocumentExtraction, ExtractedField.extraction_id == DocumentExtraction.id)
            .filter(
                ExtractedField.id == field_id,
                DocumentExtraction.document_id == document.id,
            )
            .first()
        )
        if not field:
            logger.warning("Field not found: field_id=%d in doc_id=%d", field_id, document_id)
            raise ResourceNotFoundError(resource_name="ExtractedField", resource_id=field_id)

        # 3. Preserve original value if not already captured
        if not field.original_value:
            field.original_value = (
                field.field_value
                if field.field_value is not None
                else json.dumps(field.structured_value)
            )

        # 4. Validate and apply scalar or structured edit
        if structured_value is not None:
            is_valid = isinstance(structured_value, (list, dict)) and len(structured_value) > 0
            validation_msg = (
                "Structured records updated and accepted by reviewer."
                if is_valid
                else "Structured value must be a non-empty list or object."
            )
            field.structured_value = structured_value
            if new_value is not None and new_value.strip():
                field.field_value = new_value.strip()
            elif isinstance(structured_value, list):
                field.field_value = f"{len(structured_value)} record(s)"
        else:
            scalar_val = (new_value or "").strip()
            is_valid, validation_msg = self.validate_field_value(field.field_name, scalar_val)
            if field.is_sensitive and scalar_val:
                if not scalar_val.startswith("*"):
                    scalar_val = mask_sensitive_identifier(scalar_val)
                if is_valid:
                    validation_msg = "Sensitive identifier updated and masked by reviewer."
            field.field_value = scalar_val

        # 5. Update field metadata
        field.is_edited = True
        field.is_validated = is_valid
        field.validation_message = validation_msg
        field.confidence_score = 1.0 if is_valid else 0.50

        # 6. Record audit trail in processing_logs (mask sensitive values)
        logged_val = "[MASKED]" if field.is_sensitive else (field.field_value or "")
        log = ProcessingLog(
            document_id=document.id,
            stage="human_review",
            status="completed" if is_valid else "warning",
            message=f"Field '{field.field_name}' updated by user to '{logged_val}' (valid={is_valid})",
            execution_time_ms=0.0,
        )
        db.add(log)

        db.commit()
        db.refresh(field)

        workflow_service.sync_on_field_review(db=db, document_id=document.id, user_id=user_id)
        try:
            from app.services.document_search_service import document_search_service
            document_search_service.sync_document_index(db, document.id, commit=True)
        except Exception:
            pass

        logger.info("Field %d ('%s') updated by user_id=%d on doc_id=%d", field.id, field.field_name, user_id, document_id)
        return field

    def approve_field(
        self,
        db: Session,
        document_id: int,
        field_id: int,
        user_id: int,
    ) -> ExtractedField:
        """
        Approves an extracted field, marking it validated and clearing review requirements.
        """
        # 1. Verify document ownership
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Field approval rejected: doc_id=%d not found or unauthorized for user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        # 2. Retrieve field
        field = (
            db.query(ExtractedField)
            .join(DocumentExtraction, ExtractedField.extraction_id == DocumentExtraction.id)
            .filter(
                ExtractedField.id == field_id,
                DocumentExtraction.document_id == document.id,
            )
            .first()
        )
        if not field:
            raise ResourceNotFoundError(resource_name="ExtractedField", resource_id=field_id)

        # 3. Mark as validated and approved
        field.is_validated = True
        field.validation_message = "Approved by reviewer"
        if field.confidence_score is not None and field.confidence_score < 0.70:
            field.confidence_score = 0.90

        # 4. Record audit log
        log = ProcessingLog(
            document_id=document.id,
            stage="human_review",
            status="completed",
            message=f"Field '{field.field_name}' verified and approved by reviewer",
            execution_time_ms=0.0,
        )
        db.add(log)

        db.commit()
        db.refresh(field)

        workflow_service.sync_on_field_review(db=db, document_id=document.id, user_id=user_id)
        try:
            from app.services.document_search_service import document_search_service
            document_search_service.sync_document_index(db, document.id, commit=True)
        except Exception:
            pass

        logger.info("Field %d ('%s') approved by user_id=%d on doc_id=%d", field.id, field.field_name, user_id, document_id)
        return field


# Singleton instance
review_service = ReviewService()
