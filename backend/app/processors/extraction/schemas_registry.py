"""
Canonical Document-Category Extraction Schema Registry (Phase 13.3).
Defines field names, scalar/list/table shapes, sensitivity flags, nested item
structures, and concise AI extraction descriptions using Phase 12 extractors
as the single source of truth.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from app.processors.classification import DocumentCategory


@dataclass(frozen=True)
class FieldSchemaSpec:
    """Schema definition for an individual allowed extraction field."""
    name: str
    field_type: str  # "scalar" | "list" | "table"
    value_type: str  # "string" | "number" | "integer" | "date" | "list" | "table"
    description: str
    is_sensitive: bool = False
    item_schema: Optional[Dict[str, str]] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "field_type": self.field_type,
            "value_type": self.value_type,
            "description": self.description,
            "is_sensitive": self.is_sensitive,
        }
        if self.item_schema is not None:
            payload["item_schema"] = dict(self.item_schema)
        return payload


@dataclass(frozen=True)
class CategorySchemaSpec:
    """Schema definition for all allowed fields of a document category."""
    category: str
    description: str
    fields: Dict[str, FieldSchemaSpec] = field(default_factory=dict)

    def to_prompt_schema(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "description": self.description,
            "fields": {fname: spec.to_dict() for fname, spec in self.fields.items()},
        }


def _build_category(category: str, description: str, specs: list[FieldSchemaSpec]) -> CategorySchemaSpec:
    return CategorySchemaSpec(
        category=category,
        description=description,
        fields={s.name: s for s in specs},
    )


EXTRACTION_SCHEMAS: Dict[str, CategorySchemaSpec] = {
    DocumentCategory.RESUME.value: _build_category(
        DocumentCategory.RESUME.value,
        "Resume or Curriculum Vitae extraction schema.",
        [
            FieldSchemaSpec("full_name", "scalar", "string", "Candidate full name"),
            FieldSchemaSpec("email", "scalar", "string", "Primary email address"),
            FieldSchemaSpec("phone", "scalar", "string", "Contact phone number"),
            FieldSchemaSpec("location", "scalar", "string", "City, state, or country"),
            FieldSchemaSpec("linkedin_url", "scalar", "string", "LinkedIn profile URL"),
            FieldSchemaSpec("github_url", "scalar", "string", "GitHub profile URL"),
            FieldSchemaSpec("professional_summary", "scalar", "string", "Career summary or objective"),
            FieldSchemaSpec("skills", "scalar", "string", "Comma-separated technical skills"),
            FieldSchemaSpec("degree", "scalar", "string", "Highest or primary academic degree"),
            FieldSchemaSpec("institution", "scalar", "string", "Educational institution name"),
            FieldSchemaSpec("specialization", "scalar", "string", "Academic major or specialization"),
            FieldSchemaSpec("cgpa", "scalar", "number", "CGPA or GPA numeric score"),
            FieldSchemaSpec("percentage", "scalar", "number", "Academic percentage score"),
            FieldSchemaSpec("graduation_year", "scalar", "integer", "4-digit graduation year"),
            FieldSchemaSpec("dates", "scalar", "string", "Primary date range"),
            FieldSchemaSpec(
                "work_experience",
                "table",
                "table",
                "Ordered list of work experience entries",
                item_schema={"job_title": "string", "employer": "string", "dates": "string", "highlights": "list"},
            ),
            FieldSchemaSpec("job_titles", "list", "list", "List of job titles", item_schema={"item": "string"}),
            FieldSchemaSpec("employers", "list", "list", "List of employer names", item_schema={"item": "string"}),
            FieldSchemaSpec("employment_dates", "list", "list", "List of employment date ranges", item_schema={"item": "string"}),
            FieldSchemaSpec("certifications", "list", "list", "List of certifications", item_schema={"item": "string"}),
            FieldSchemaSpec("projects", "list", "list", "List of projects", item_schema={"item": "string"}),
            FieldSchemaSpec("languages", "list", "list", "List of spoken or written languages", item_schema={"item": "string"}),
        ],
    ),
    DocumentCategory.INVOICE.value: _build_category(
        DocumentCategory.INVOICE.value,
        "Commercial or tax invoice extraction schema.",
        [
            FieldSchemaSpec("invoice_number", "scalar", "string", "Unique invoice identifier"),
            FieldSchemaSpec("invoice_date", "scalar", "date", "Invoice issue date (YYYY-MM-DD)"),
            FieldSchemaSpec("due_date", "scalar", "date", "Payment due date (YYYY-MM-DD)"),
            FieldSchemaSpec("vendor_name", "scalar", "string", "Supplier or seller name"),
            FieldSchemaSpec("vendor_address", "scalar", "string", "Vendor street/mailing address"),
            FieldSchemaSpec("vendor_tax_id", "scalar", "string", "Vendor tax/VAT/GST identifier"),
            FieldSchemaSpec("customer_name", "scalar", "string", "Billed customer name"),
            FieldSchemaSpec("customer_address", "scalar", "string", "Customer street/mailing address"),
            FieldSchemaSpec("customer_tax_id", "scalar", "string", "Customer tax/VAT/GST identifier"),
            FieldSchemaSpec("currency", "scalar", "string", "3-letter currency code (e.g., USD, EUR, INR)"),
            FieldSchemaSpec("subtotal", "scalar", "number", "Pre-tax subtotal amount"),
            FieldSchemaSpec("tax_amount", "scalar", "number", "Total tax/VAT/GST amount"),
            FieldSchemaSpec("discount", "scalar", "number", "Discount amount"),
            FieldSchemaSpec("total_amount", "scalar", "number", "Final invoice total amount due"),
            FieldSchemaSpec("payment_terms", "scalar", "string", "Payment terms (e.g., Net 30)"),
            FieldSchemaSpec(
                "line_items",
                "table",
                "table",
                "Ordered invoice line items",
                item_schema={"description": "string", "quantity": "number", "unit_price": "number", "line_total": "number"},
            ),
        ],
    ),
    DocumentCategory.RECEIPT.value: _build_category(
        DocumentCategory.RECEIPT.value,
        "Point-of-sale or payment receipt extraction schema.",
        [
            FieldSchemaSpec("merchant_name", "scalar", "string", "Store or merchant name"),
            FieldSchemaSpec("merchant_address", "scalar", "string", "Merchant store address"),
            FieldSchemaSpec("receipt_number", "scalar", "string", "Receipt or reference number"),
            FieldSchemaSpec("transaction_date", "scalar", "date", "Purchase date (YYYY-MM-DD)"),
            FieldSchemaSpec("transaction_time", "scalar", "string", "Purchase time"),
            FieldSchemaSpec("payment_method", "scalar", "string", "Payment method used"),
            FieldSchemaSpec("currency", "scalar", "string", "3-letter currency code"),
            FieldSchemaSpec("tax_amount", "scalar", "number", "Tax amount charged"),
            FieldSchemaSpec("discount", "scalar", "number", "Discount applied"),
            FieldSchemaSpec("total_amount", "scalar", "number", "Total amount paid"),
            FieldSchemaSpec(
                "purchased_items",
                "table",
                "table",
                "Ordered purchased items",
                item_schema={"item_name": "string", "quantity": "number", "unit_price": "number", "item_total": "number"},
            ),
        ],
    ),
    DocumentCategory.IDENTITY_DOCUMENT.value: _build_category(
        DocumentCategory.IDENTITY_DOCUMENT.value,
        "Identity document extraction schema (sensitive numbers must be masked).",
        [
            FieldSchemaSpec("identity_document_type", "scalar", "string", "Type of ID (Passport, Driver License, National ID)"),
            FieldSchemaSpec("document_number", "scalar", "string", "Masked document identifier", is_sensitive=True),
            FieldSchemaSpec("full_name", "scalar", "string", "Document holder full name"),
            FieldSchemaSpec("date_of_birth", "scalar", "date", "Holder date of birth (YYYY-MM-DD)"),
            FieldSchemaSpec("issue_date", "scalar", "date", "Document issue date (YYYY-MM-DD)"),
            FieldSchemaSpec("expiry_date", "scalar", "date", "Document expiry date (YYYY-MM-DD)"),
            FieldSchemaSpec("issuing_authority", "scalar", "string", "Government issuing authority"),
            FieldSchemaSpec("nationality", "scalar", "string", "Holder nationality"),
        ],
    ),
    DocumentCategory.ACADEMIC_CERTIFICATE.value: _build_category(
        DocumentCategory.ACADEMIC_CERTIFICATE.value,
        "Academic certificate, degree, or transcript extraction schema.",
        [
            FieldSchemaSpec("student_name", "scalar", "string", "Student or recipient full name"),
            FieldSchemaSpec("institution", "scalar", "string", "University, college, or board name"),
            FieldSchemaSpec("qualification", "scalar", "string", "Degree or diploma title"),
            FieldSchemaSpec("specialization", "scalar", "string", "Field of study or specialization"),
            FieldSchemaSpec("academic_year", "scalar", "string", "Academic session or batch"),
            FieldSchemaSpec("graduation_year", "scalar", "integer", "4-digit graduation year"),
            FieldSchemaSpec("certificate_number", "scalar", "string", "Certificate or registration number"),
            FieldSchemaSpec("cgpa", "scalar", "number", "CGPA or GPA score"),
            FieldSchemaSpec("percentage", "scalar", "number", "Percentage marks"),
            FieldSchemaSpec("awarding_authority", "scalar", "string", "Registrar or examination authority"),
            FieldSchemaSpec(
                "grades",
                "table",
                "table",
                "Ordered subject grade rows",
                item_schema={"subject": "string", "grade": "string", "credits": "string"},
            ),
        ],
    ),
    DocumentCategory.BANK_STATEMENT.value: _build_category(
        DocumentCategory.BANK_STATEMENT.value,
        "Bank statement extraction schema (account numbers must be masked).",
        [
            FieldSchemaSpec("bank_name", "scalar", "string", "Financial institution name"),
            FieldSchemaSpec("account_holder", "scalar", "string", "Account holder name"),
            FieldSchemaSpec("account_number", "scalar", "string", "Masked bank account number", is_sensitive=True),
            FieldSchemaSpec("statement_period", "scalar", "string", "Statement start and end period"),
            FieldSchemaSpec("currency", "scalar", "string", "3-letter currency code"),
            FieldSchemaSpec("opening_balance", "scalar", "number", "Statement opening balance"),
            FieldSchemaSpec("closing_balance", "scalar", "number", "Statement closing balance"),
            FieldSchemaSpec("total_credits", "scalar", "number", "Total credit amount"),
            FieldSchemaSpec("total_debits", "scalar", "number", "Total debit amount"),
            FieldSchemaSpec(
                "transactions",
                "table",
                "table",
                "Ordered ledger transaction entries",
                item_schema={
                    "transaction_date": "date",
                    "description": "string",
                    "reference": "string",
                    "debit_amount": "number",
                    "credit_amount": "number",
                    "running_balance": "number",
                },
            ),
        ],
    ),
    DocumentCategory.LEGAL_DOCUMENT.value: _build_category(
        DocumentCategory.LEGAL_DOCUMENT.value,
        "Legal agreement or contract informational extraction schema.",
        [
            FieldSchemaSpec("legal_document_type", "scalar", "string", "Document type (NDA, Lease, Service Agreement)"),
            FieldSchemaSpec("title", "scalar", "string", "Document title"),
            FieldSchemaSpec("effective_date", "scalar", "date", "Effective date (YYYY-MM-DD)"),
            FieldSchemaSpec("execution_date", "scalar", "date", "Execution date (YYYY-MM-DD)"),
            FieldSchemaSpec("expiry_date", "scalar", "date", "Expiry or termination date (YYYY-MM-DD)"),
            FieldSchemaSpec("jurisdiction", "scalar", "string", "Governing law or jurisdiction"),
            FieldSchemaSpec("contract_value", "scalar", "number", "Total contract monetary value"),
            FieldSchemaSpec("parties_involved", "list", "list", "Contracting parties", item_schema={"item": "string"}),
            FieldSchemaSpec("important_dates", "list", "list", "Chronological key dates", item_schema={"item": "string"}),
            FieldSchemaSpec("clause_headings", "list", "list", "Ordered section/clause headings", item_schema={"item": "string"}),
            FieldSchemaSpec("signatories", "list", "list", "Signatory names", item_schema={"item": "string"}),
        ],
    ),
    DocumentCategory.UNKNOWN.value: _build_category(
        DocumentCategory.UNKNOWN.value,
        "Conservative fallback extraction schema for unrecognized documents.",
        [
            FieldSchemaSpec("email", "scalar", "string", "Contact email address"),
            FieldSchemaSpec("phone", "scalar", "string", "Contact telephone number"),
            FieldSchemaSpec("linkedin_url", "scalar", "string", "LinkedIn profile URL"),
            FieldSchemaSpec("github_url", "scalar", "string", "GitHub profile URL"),
            FieldSchemaSpec("dates", "scalar", "string", "Primary date or date range"),
        ],
    ),
}


def get_extraction_schema(category: Optional[str]) -> CategorySchemaSpec:
    """
    Returns the canonical CategorySchemaSpec for category, falling back safely
    to the conservative 'unknown' schema when category is missing or unrecognized.
    """
    normalized = (category or DocumentCategory.UNKNOWN.value).strip().lower()
    return EXTRACTION_SCHEMAS.get(normalized, EXTRACTION_SCHEMAS[DocumentCategory.UNKNOWN.value])

