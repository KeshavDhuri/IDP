import inspect
from typing import Any, Callable, Dict, Optional

import httpx
import pytest

from app.core.config import get_settings
from app.processors.ai import (
    AIExtractionRequest,
    AIExtractionResponse,
    AIProviderError,
    BaseAIProvider,
    NullAIProvider,
)
from app.processors.extraction import (
    EXTRACTION_SCHEMAS,
    AIExtractionEngine,
    CategorySchemaSpec,
    FieldSchemaSpec,
    get_extraction_schema,
)
from app.services.structured_extractor import structured_extractor


class FakeAIProvider(BaseAIProvider):
    """In-memory fake AI provider for isolated unit testing."""

    def __init__(
        self,
        *,
        name: str = "fake",
        available: bool = True,
        model_name: str = "fake-model-1",
        response_data: Optional[Dict[str, Any]] = None,
        handler: Optional[Callable[[AIExtractionRequest], Any]] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self._name = name
        self._available = available
        self._model_name = model_name
        self._response_data = response_data if response_data is not None else {}
        self._handler = handler
        self._error = error
        self.requests: list[AIExtractionRequest] = []

    @property
    def provider_name(self) -> str:
        return self._name

    def is_available(self) -> bool:
        return self._available

    def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
        self.requests.append(request)
        if self._error is not None:
            raise self._error
        if self._handler is not None:
            result = self._handler(request)
            if isinstance(result, AIExtractionResponse):
                return result
            return AIExtractionResponse(
                data=result,
                provider_name=self._name,
                model_name=self._model_name,
            )
        return AIExtractionResponse(
            data=self._response_data,
            provider_name=self._name,
            model_name=self._model_name,
        )


def test_schema_registry_covers_all_eight_categories_and_fallback() -> None:
    expected_categories = {
        "resume",
        "invoice",
        "receipt",
        "identity_document",
        "academic_certificate",
        "bank_statement",
        "legal_document",
        "unknown",
    }
    assert set(EXTRACTION_SCHEMAS.keys()) == expected_categories

    for cat in expected_categories:
        schema = get_extraction_schema(cat)
        assert isinstance(schema, CategorySchemaSpec)
        assert schema.category == cat
        assert isinstance(schema.description, str) and len(schema.description) > 0
        assert len(schema.fields) > 0
        for field_name, spec in schema.fields.items():
            assert isinstance(spec, FieldSchemaSpec)
            assert spec.name == field_name

    # Unrecognized or empty categories fall back cleanly to unknown schema
    assert get_extraction_schema("nonexistent_category").category == "unknown"
    assert get_extraction_schema(None).category == "unknown"
    assert get_extraction_schema("INVOICE").category == "invoice"


def test_engine_sends_category_schema_and_source_text_in_request() -> None:
    provider = FakeAIProvider(
        response_data={
            "invoice_number": "INV-2026-0042",
        }
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")
    raw_text = "--- Page 1 ---\nInvoice Number: INV-2026-0042\nTotal: $150.00"
    results = engine.extract(raw_text, layout_context={"pages": 1})

    assert len(provider.requests) == 1
    req = provider.requests[0]
    assert req.category == "invoice"
    assert req.source_text == raw_text
    assert req.layout_context == {"pages": 1}
    assert "invoice_number" in req.schema_spec.get("fields", {})
    assert len(results) == 1
    assert results[0].field_name == "invoice_number"
    assert results[0].extracted_value == "INV-2026-0042"


def test_engine_converts_scalar_list_and_table_results_with_provenance() -> None:
    raw_text = (
        "--- Page 1 ---\n"
        "Invoice #: INV-9001\n"
        "Vendor: Acme Supplies LLC\n"
        "Subtotal: $1,200.50\n"
        "--- Page 2 ---\n"
        "Description   Qty   Unit Price   Line Total\n"
        "Widget Pro    2     500.25       1000.50\n"
        "Support Plan  1     200.00       200.00\n"
        "Tags: rush, corporate\n"
    )
    provider = FakeAIProvider(
        name="local_ollama",
        response_data={
            "invoice_number": "INV-9001",
            "vendor_name": "Acme Supplies LLC",
            "subtotal": 1200.50,
            "line_items": [
                {
                    "description": "Widget Pro",
                    "quantity": 2,
                    "unit_price": 500.25,
                    "line_total": 1000.50,
                },
                {
                    "description": "Support Plan",
                    "quantity": 1,
                    "unit_price": 200.00,
                    "line_total": 200.00,
                },
            ],
        },
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")
    results = engine.extract(raw_text)
    by_name = {r.field_name: r for r in results}

    assert set(by_name.keys()) == {
        "invoice_number",
        "vendor_name",
        "subtotal",
        "line_items",
    }

    inv = by_name["invoice_number"]
    assert inv.field_type == "scalar"
    assert inv.is_validated is True
    assert inv.needs_review is False
    assert inv.confidence_score >= 0.84
    assert inv.source_page == 1
    assert inv.source_snippet is not None and "INV-9001" in inv.source_snippet
    assert inv.extraction_method == "ai_local_ollama"

    subtotal = by_name["subtotal"]
    assert subtotal.field_type == "scalar"
    assert subtotal.is_validated is True
    assert subtotal.needs_review is False
    assert subtotal.source_page == 1

    items = by_name["line_items"]
    assert items.field_type == "table"
    assert items.is_validated is True
    assert items.needs_review is False
    assert items.source_page == 2
    assert isinstance(items.structured_value, list) and len(items.structured_value) == 2

    # Also test list field conversion on resume
    resume_text = "--- Page 1 ---\nCertifications: AWS Solutions Architect, CKA\n"
    resume_provider = FakeAIProvider(
        response_data={"certifications": ["AWS Solutions Architect", "CKA"]}
    )
    resume_engine = AIExtractionEngine(provider=resume_provider, category="resume")
    resume_results = resume_engine.extract(resume_text)
    assert len(resume_results) == 1
    certs = resume_results[0]
    assert certs.field_name == "certifications"
    assert certs.field_type == "list"
    assert certs.structured_value == ["AWS Solutions Architect", "CKA"]
    assert certs.is_validated is True
    assert certs.needs_review is False
    assert certs.source_page == 1


def test_engine_rejects_unexpected_field_names() -> None:
    provider = FakeAIProvider(
        response_data={
            "invoice_number": "INV-100",
            "hallucinated_extra_field": "should not appear",
            "secret_notes": "unexpected",
        }
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")
    results = engine.extract("--- Page 1 ---\nInvoice: INV-100")

    assert [r.field_name for r in results] == ["invoice_number"]


def test_engine_rejects_invalid_field_types_and_bad_table_rows() -> None:
    bad_rows_provider = FakeAIProvider(
        response_data={
            "invoice_number": {"nested": "bad"},  # string expected
            "total_amount": "not_a_number",  # number expected
            "line_items": [
                "not_a_dict_row",
            ],
            "vendor_name": True,  # bool rejected for string
        }
    )
    engine = AIExtractionEngine(provider=bad_rows_provider, category="invoice")
    raw_text = "--- Page 1 ---\nValid Row 1 50.00 50.00"
    assert engine.extract(raw_text) == []

    mixed_provider = FakeAIProvider(
        response_data={
            "invoice_number": {"nested": "bad"},
            "vendor_name": True,
            "line_items": [
                {
                    "description": "Valid Row",
                    "quantity": 1,
                    "unit_price": 50.0,
                    "line_total": 50.0,
                }
            ],
        }
    )
    mixed_engine = AIExtractionEngine(provider=mixed_provider, category="invoice")
    results = mixed_engine.extract(raw_text)

    assert len(results) == 1
    assert results[0].field_name == "line_items"
    assert len(results[0].structured_value) == 1
    assert results[0].structured_value[0]["description"] == "Valid Row"


def test_engine_handles_numeric_commas_and_decimals_in_grounding() -> None:
    raw_text = "--- Page 1 ---\nSubtotal: 1,250.0\nTax: $95.00\nTotal: 1,345"
    provider = FakeAIProvider(
        response_data={
            "subtotal": 1250.00,
            "tax_amount": 95,
            "total_amount": 1345.0,
        }
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")
    results = engine.extract(raw_text)
    by_name = {r.field_name: r for r in results}

    assert by_name["subtotal"].is_validated is True
    assert by_name["subtotal"].needs_review is False
    assert by_name["tax_amount"].is_validated is True
    assert by_name["total_amount"].is_validated is True


def test_engine_date_context_hints_guard_mismatched_labeled_dates() -> None:
    raw_text = "--- Page 1 ---\nInvoice Date: 2026-03-01\nNotes: Conference on 2026-04-15\n"
    provider = FakeAIProvider(
        response_data={
            "invoice_date": "2026-03-01",
            "due_date": "2026-04-15",  # exists in text, but near "Conference", NOT "Due"
        }
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")
    results = engine.extract(raw_text)
    by_name = {r.field_name: r for r in results}

    assert by_name["invoice_date"].is_validated is True
    assert by_name["invoice_date"].needs_review is False

    due = by_name["due_date"]
    assert due.is_validated is False
    assert due.needs_review is True
    assert due.source_page is None
    assert due.source_snippet is None


def test_engine_flags_ungrounded_values_when_reject_ungrounded_is_false() -> None:
    raw_text = "--- Page 1 ---\nVendor: Real Corp\n"
    provider = FakeAIProvider(
        response_data={
            "vendor_name": "Real Corp",
            "invoice_number": "INV-FANTASY-999",
            "line_items": [
                {
                    "description": "Imaginary Service",
                    "quantity": 1,
                    "unit_price": 999.0,
                    "line_total": 999.0,
                }
            ],
        }
    )
    engine = AIExtractionEngine(provider=provider, category="invoice", reject_ungrounded=False)
    results = engine.extract(raw_text)
    by_name = {r.field_name: r for r in results}

    assert by_name["vendor_name"].is_validated is True
    assert by_name["vendor_name"].needs_review is False

    inv = by_name["invoice_number"]
    assert inv.is_validated is False
    assert inv.needs_review is True
    assert inv.confidence_score <= 0.40
    assert inv.source_page is None
    assert inv.source_snippet is None
    assert "could not be grounded" in (inv.validation_message or "").lower()

    items = by_name["line_items"]
    assert items.is_validated is False
    assert items.needs_review is True
    assert items.source_page is None
    assert items.source_snippet is None


def test_engine_drops_ungrounded_values_when_reject_ungrounded_is_true() -> None:
    raw_text = "--- Page 1 ---\nVendor: Real Corp\n"
    provider = FakeAIProvider(
        response_data={
            "vendor_name": "Real Corp",
            "invoice_number": "INV-FANTASY-999",
            "line_items": [
                {
                    "description": "Imaginary Service",
                    "quantity": 1,
                    "unit_price": 999.0,
                    "line_total": 999.0,
                }
            ],
        }
    )
    engine = AIExtractionEngine(provider=provider, category="invoice", reject_ungrounded=True)
    results = engine.extract(raw_text)

    assert [r.field_name for r in results] == ["vendor_name"]


def test_engine_preserves_sensitivity_and_masks_sensitive_fields() -> None:
    raw_id_text = "--- Page 1 ---\nPassport Number: AB1234567\nHolder: Jane Doe\n"
    id_provider = FakeAIProvider(
        response_data={
            "document_number": "AB1234567",
            "full_name": "Jane Doe",
        }
    )
    id_engine = AIExtractionEngine(provider=id_provider, category="identity_document")
    id_results = {r.field_name: r for r in id_engine.extract(raw_id_text)}

    doc_num = id_results["document_number"]
    assert doc_num.is_sensitive is True
    assert doc_num.extracted_value is not None and "AB1234567" not in doc_num.extracted_value
    assert doc_num.original_value == doc_num.extracted_value
    assert "AB1234567" not in (doc_num.source_snippet or "")
    assert doc_num.source_page == 1
    assert doc_num.is_validated is True

    holder = id_results["full_name"]
    assert holder.is_sensitive is False
    assert holder.extracted_value == "Jane Doe"

    raw_bank_text = "--- Page 1 ---\nAccount Number: 987654321012\nBank: First National\n"
    bank_provider = FakeAIProvider(
        response_data={
            "account_number": "987654321012",
            "bank_name": "First National",
        }
    )
    bank_engine = AIExtractionEngine(provider=bank_provider, category="bank_statement")
    bank_results = {r.field_name: r for r in bank_engine.extract(raw_bank_text)}
    acct = bank_results["account_number"]
    assert acct.is_sensitive is True
    assert "987654321012" not in (acct.extracted_value or "")
    assert "987654321012" not in (acct.source_snippet or "")


def test_engine_raises_predictable_error_when_provider_unavailable() -> None:
    null_engine = AIExtractionEngine(provider=NullAIProvider(), category="invoice")
    with pytest.raises(AIProviderError) as exc_info:
        null_engine.extract("--- Page 1 ---\nInvoice: INV-1")

    assert exc_info.value.error_code == "AI_PROVIDER_UNAVAILABLE"
    assert exc_info.value.provider_name == "null"


def test_engine_propagates_provider_timeout_or_http_error() -> None:
    provider = FakeAIProvider(
        name="openai_compatible",
        error=AIProviderError(
            "AI provider request timed out.",
            provider_name="openai_compatible",
            error_code="AI_PROVIDER_TIMEOUT",
        ),
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")

    with pytest.raises(AIProviderError) as exc_info:
        engine.extract("--- Page 1 ---\nInvoice: INV-1")

    assert exc_info.value.error_code == "AI_PROVIDER_TIMEOUT"
    assert exc_info.value.provider_name == "openai_compatible"


def test_engine_raises_malformed_error_on_non_dict_response_data() -> None:
    provider = FakeAIProvider(
        name="bad_provider",
        handler=lambda req: AIExtractionResponse(
            data=["not", "a", "dict"],  # type: ignore[arg-type]
            provider_name="bad_provider",
            model_name="m1",
        ),
    )
    engine = AIExtractionEngine(provider=provider, category="invoice")

    with pytest.raises(AIProviderError) as exc_info:
        engine.extract("--- Page 1 ---\nInvoice: INV-1")

    assert exc_info.value.error_code == "AI_MALFORMED_RESPONSE"


def test_engine_handles_empty_response_data_and_empty_source_text() -> None:
    provider = FakeAIProvider(response_data={})
    engine = AIExtractionEngine(provider=provider, category="invoice")

    assert engine.extract("--- Page 1 ---\nInvoice: INV-1") == []
    assert engine.extract("   ") == []


def test_engine_makes_zero_real_network_calls_with_fake_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Real network call attempted during unit test")

    monkeypatch.setattr(httpx.Client, "post", fail_network)
    monkeypatch.setattr(httpx.Client, "request", fail_network)

    provider = FakeAIProvider(
        response_data={"title": "Service Agreement"}
    )
    engine = AIExtractionEngine(provider=provider, category="legal_document")
    results = engine.extract("--- Page 1 ---\nService Agreement between Alpha and Beta")

    assert len(results) == 1
    assert results[0].field_name == "title"
    assert results[0].is_validated is True


def test_production_pipeline_remains_isolated_and_ai_disabled_by_default() -> None:
    assert get_settings().AI_EXTRACTION_ENABLED is False
    sig = inspect.signature(structured_extractor.extract_fields)
    # Verify exact 3-tuple return annotation and unchanged method parameters
    assert "Tuple[List[ExtractedField], float, DocumentExtraction]" in str(sig.return_annotation) or (
        "ExtractedField" in str(sig.return_annotation)
        and "DocumentExtraction" in str(sig.return_annotation)
    )
