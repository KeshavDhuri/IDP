import importlib
import logging
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Generator, Optional

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.main import app
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.ai import (
    AIExtractionRequest,
    AIExtractionResponse,
    AIProviderError,
    BaseAIProvider,
    NullAIProvider,
    OpenAICompatibleProvider,
    classify_provider_locality,
    enforce_ai_privacy_policy,
)
from app.processors.extraction import (
    ExtractionMode,
    evidence_verifier,
    hybrid_orchestrator,
    shared_validator,
)
from app.processors.field_extractors.base import ExtractionResult
from app.processors.layout_extractor import (
    BoundingBox,
    LayoutBlock,
    LayoutColumn,
    LayoutDocument,
    LayoutLine,
    LayoutPage,
    LayoutTable,
    LayoutTableCell,
    LayoutTableRow,
    LayoutWord,
)
from app.services.review_service import review_service
from app.services.structured_extractor import structured_extractor
from app.services.workflow_service import workflow_service

client = TestClient(app)


class FakeAIProvider(BaseAIProvider):
    """In-memory deterministic fake AI provider for isolated hybrid testing."""

    def __init__(
        self,
        *,
        name: str = "fake_local",
        available: bool = True,
        response_data: Optional[Dict[str, Any]] = None,
        handler: Optional[Callable[[AIExtractionRequest], Any]] = None,
        error: Optional[Exception] = None,
        is_external: Optional[bool] = False,
        base_url: Optional[str] = None,
    ) -> None:
        self._name = name
        self._available = available
        self._response_data = response_data if response_data is not None else {}
        self._handler = handler
        self._error = error
        self.is_external = is_external
        if base_url is not None:
            self._base_url = base_url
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
            return AIExtractionResponse(data=result, provider_name=self._name, model_name="fake-v1")
        return AIExtractionResponse(
            data=self._response_data,
            provider_name=self._name,
            model_name="fake-v1",
        )


def _enabled_settings(**overrides: Any) -> Settings:
    params = {
        "AI_EXTRACTION_ENABLED": True,
        "AI_PROVIDER": "ollama",
        "AI_MODEL": "llama3.1",
        "AI_BASE_URL": "http://localhost:11434/v1",
        "AI_ALLOW_EXTERNAL_PROVIDERS": False,
        "AI_REDACT_PII_FOR_EXTERNAL": True,
        "DEFAULT_CONFIDENCE_THRESHOLD": 0.70,
    }
    params.update(overrides)
    return Settings(**params)


@pytest.fixture(scope="function")
def db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    email = f"hybrid_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("HybridPass123!"),
        full_name="Hybrid Tester",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user

    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
    if doc_ids:
        wf_ids = [w.id for w in db.query(DocumentWorkflow.id).filter(DocumentWorkflow.document_id.in_(doc_ids)).all()]
        if wf_ids:
            db.query(WorkflowHistory).filter(WorkflowHistory.workflow_id.in_(wf_ids)).delete(synchronize_session=False)
        db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
        ext_ids = [e.id for e in db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids)).all()]
        if ext_ids:
            db.query(ExtractedField).filter(ExtractedField.extraction_id.in_(ext_ids)).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def other_user(db: Session) -> Generator[User, None, None]:
    email = f"hybrid_other_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("HybridOther123!"),
        full_name="Other Hybrid Tester",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user

    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
    if doc_ids:
        db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


def _auth_header(user: User) -> Dict[str, str]:
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


def _create_synthetic_doc(
    db: Session,
    user: User,
    *,
    raw_text: str,
    doc_type: str = "invoice",
    confidence: float = 0.92,
) -> Document:
    doc = Document(
        user_id=user.id,
        filename=f"{doc_type}_synthetic.pdf",
        stored_filename=f"missing_{uuid.uuid4().hex}.pdf",
        file_path=f"storage/uploads/missing_{uuid.uuid4().hex}.pdf",
        file_size=512,
        mime_type="application/pdf",
        status="completed",
        document_type=doc_type,
        classification_confidence=confidence,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    cls = DocumentClassification(
        document_id=doc.id,
        document_type=doc_type,
        confidence_score=confidence,
        matched_keywords=[doc_type],
        classification_reason="Synthetic classification",
        needs_review=False,
    )
    ext = DocumentExtraction(
        document_id=doc.id,
        raw_text=raw_text,
        extraction_method="pymupdf",
        processing_time_ms=10.0,
    )
    db.add(cls)
    db.add(ext)
    db.commit()
    db.refresh(doc)
    return doc


# =============================================================================
# A. Hybrid Orchestration Tests
# =============================================================================


def test_rule_only_mode_never_invokes_ai() -> None:
    provider = FakeAIProvider(response_data={"vendor_name": "Should Not Run"})
    text = "Invoice Number: INV-101\nVendor: Northwind Corp\nTotal Amount: $200.00"
    outcome = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=text,
        mode="rule_based",
        provider=provider,
        app_settings=_enabled_settings(),
    )

    assert outcome.mode_executed == "rule_based"
    assert outcome.ai_invoked is False
    assert provider.requests == []
    assert any(r.field_name == "invoice_number" for r in outcome.results)


def test_ai_only_mode_succeeds_and_fails_clearly_when_disabled_or_unavailable() -> None:
    provider = FakeAIProvider(
        response_data={"invoice_number": "INV-AI-77", "vendor_name": "Cloudware Inc", "total_amount": 300.0}
    )
    text = "Ref: INV-AI-77 Issued by Cloudware Inc Amount $300.00"
    outcome = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=text,
        mode="ai",
        provider=provider,
        app_settings=_enabled_settings(),
    )
    assert outcome.mode_executed == "ai"
    assert outcome.ai_invoked is True
    assert outcome.ai_succeeded is True
    assert {r.field_name for r in outcome.results} == {"invoice_number", "vendor_name", "total_amount"}

    with pytest.raises(AIProviderError) as disabled_exc:
        hybrid_orchestrator.orchestrate(
            category="invoice",
            raw_text=text,
            mode="ai",
            app_settings=Settings(AI_EXTRACTION_ENABLED=False),
        )
    assert disabled_exc.value.error_code == "AI_DISABLED"

    with pytest.raises(AIProviderError) as unavail_exc:
        hybrid_orchestrator.orchestrate(
            category="invoice",
            raw_text=text,
            mode="ai",
            provider=NullAIProvider(),
            app_settings=_enabled_settings(),
        )
    assert unavail_exc.value.error_code == "AI_PROVIDER_UNAVAILABLE"


def test_hybrid_skips_ai_when_deterministic_is_complete_and_invokes_when_missing() -> None:
    provider = FakeAIProvider(response_data={"vendor_name": "Acme Corp"})

    # Complete high-confidence invoice -> AI skipped cleanly
    complete_text = (
        "Invoice Number: INV-500\n"
        "Vendor: Acme Corp\n"
        "Subtotal: $100.00\n"
        "Tax: $10.00\n"
        "Total Amount: $110.00\n"
    )
    complete_out = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=complete_text,
        mode="hybrid",
        provider=provider,
        app_settings=_enabled_settings(),
    )
    assert complete_out.ai_invoked is False
    assert provider.requests == []

    # Irregular invoice missing labeled Vendor & Invoice Number -> triggers AI recovery
    irregular_text = "Billed Services Document 2026-88B provided by Acme Corp Total Amount: $110.00"
    provider_recover = FakeAIProvider(
        response_data={"invoice_number": "2026-88B", "vendor_name": "Acme Corp"}
    )
    recover_out = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=irregular_text,
        mode="hybrid",
        provider=provider_recover,
        app_settings=_enabled_settings(),
    )
    assert recover_out.ai_invoked is True
    assert recover_out.ai_succeeded is True
    names = {r.field_name for r in recover_out.results}
    assert {"invoice_number", "vendor_name", "total_amount"}.issubset(names)


def test_hybrid_fallbacks_preserve_deterministic_on_disabled_unavailable_timeout_malformed() -> None:
    # Missing vendor triggers AI attempt in hybrid mode
    text = "Invoice Number: INV-202\nTotal Amount: $99.00"

    # 1. AI disabled
    out_disabled = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=text,
        mode="hybrid",
        provider=NullAIProvider(),
        app_settings=Settings(AI_EXTRACTION_ENABLED=False),
    )
    assert out_disabled.mode_executed == "hybrid_fallback_rule_based"
    assert any(r.field_name == "invoice_number" for r in out_disabled.results)
    assert len(out_disabled.warnings) >= 1

    # 2. Provider unavailable
    out_unavail = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=text,
        mode="hybrid",
        provider=FakeAIProvider(available=False),
        app_settings=_enabled_settings(),
    )
    assert out_unavail.mode_executed == "hybrid_fallback_rule_based"
    assert any(r.field_name == "invoice_number" for r in out_unavail.results)

    # 3. Provider timeout
    out_timeout = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=text,
        mode="hybrid",
        provider=FakeAIProvider(
            error=AIProviderError("Timeout", provider_name="ollama", error_code="AI_TIMEOUT")
        ),
        app_settings=_enabled_settings(),
    )
    assert out_timeout.ai_invoked is True
    assert out_timeout.ai_succeeded is False
    assert out_timeout.mode_executed == "hybrid_fallback_rule_based"
    assert any("AI_TIMEOUT" in w for w in out_timeout.warnings)

    # 4. Malformed response
    out_malformed = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=text,
        mode="hybrid",
        provider=FakeAIProvider(
            handler=lambda req: AIExtractionResponse(data=["bad"], provider_name="ollama")  # type: ignore[arg-type]
        ),
        app_settings=_enabled_settings(),
    )
    assert out_malformed.mode_executed == "hybrid_fallback_rule_based"
    assert any(r.field_name == "invoice_number" for r in out_malformed.results)


def test_hybrid_agreement_disagreement_incomplete_tables_and_ungrounded_handling() -> None:
    text = (
        "Invoice Number: INV-333\n"
        "Document Vendor Entity: Beta Supplies Ltd\n"
        "Item: Cloud Seat | Qty 2 | Rate 50.00 | Line 100.00\n"
        "Subtotal: $100.00\n"
        "Total Amount: $100.00\n"
    )
    # AI agrees on invoice_number & recovers vendor_name & table line_items,
    # conflicts on total_amount (grounded elsewhere? no, $120 isn't grounded; test conflict with grounded amount 50.00!),
    # and hallucinates payment_terms
    conflict_text = text + "\nPartial deposit paid: $50.00"
    provider = FakeAIProvider(
        response_data={
            "invoice_number": "INV-333",
            "vendor_name": "Beta Supplies Ltd",
            "total_amount": 50.00,  # grounded in text ("50.00"), conflicts with rule 100.00!
            "payment_terms": "Net 999 Imaginary",  # ungrounded hallucination -> dropped in hybrid merge
            "line_items": [
                {
                    "description": "Cloud Seat",
                    "quantity": 2,
                    "unit_price": 50.00,
                    "line_total": 100.00,
                }
            ],
        }
    )
    out = hybrid_orchestrator.orchestrate(
        category="invoice",
        raw_text=conflict_text,
        mode="hybrid",
        provider=provider,
        app_settings=_enabled_settings(),
    )
    by_name = {r.field_name: r for r in out.results}

    # Agreement boosts confidence and marks hybrid_verified
    assert by_name["invoice_number"].extraction_method == "hybrid_verified"
    assert by_name["invoice_number"].confidence_score >= 0.95
    assert "agreement" in (by_name["invoice_number"].validation_message or "").lower()

    # Missing field + incomplete table recovered by AI
    assert by_name["vendor_name"].extracted_value == "Beta Supplies Ltd"
    assert by_name["vendor_name"].is_validated is True
    assert "line_items" in by_name and len(by_name["line_items"].structured_value) == 1

    # Conflict lowers confidence, marks unvalidated & needs_review
    tot = by_name["total_amount"]
    assert tot.extraction_method == "hybrid_conflict"
    assert tot.is_validated is False
    assert tot.needs_review is True
    assert tot.confidence_score < 0.70
    assert "conflict" in (tot.validation_message or "").lower()

    # Ungrounded AI candidate rejected cleanly in hybrid mode
    assert "payment_terms" not in by_name


# =============================================================================
# B & C. Layout Provenance, Confidence & Evidence Verification Tests
# =============================================================================


def test_layout_provenance_multicolumn_and_table_evidence() -> None:
    layout_doc = LayoutDocument(
        total_pages=2,
        extraction_method="pymupdf",
        pages=[
            LayoutPage(
                page_number=1,
                width=600.0,
                height=800.0,
                columns=[
                    LayoutColumn(0, 0.05, 0.45, ["p1_b0"]),
                    LayoutColumn(1, 0.55, 0.95, ["p1_b1"]),
                ],
                blocks=[
                    LayoutBlock(
                        block_id="p1_b0",
                        page_number=1,
                        text="Invoice Number: INV-LP-1",
                        bbox=BoundingBox(0.05, 0.10, 0.45, 0.15),
                        lines=[
                            LayoutLine(
                                "Invoice Number: INV-LP-1",
                                BoundingBox(0.05, 0.10, 0.45, 0.15),
                                words=[LayoutWord("INV-LP-1", BoundingBox(0.30, 0.10, 0.44, 0.15))],
                            )
                        ],
                    ),
                    LayoutBlock(
                        block_id="p1_b1",
                        page_number=1,
                        text="Vendor: Orion Systems",
                        bbox=BoundingBox(0.55, 0.10, 0.95, 0.15),
                        lines=[
                            LayoutLine(
                                "Vendor: Orion Systems",
                                BoundingBox(0.55, 0.10, 0.95, 0.15),
                                words=[LayoutWord("Orion", BoundingBox(0.68, 0.10, 0.78, 0.15))],
                            )
                        ],
                    ),
                ],
            ),
            LayoutPage(
                page_number=2,
                width=600.0,
                height=800.0,
                blocks=[],
                tables=[
                    LayoutTable(
                        table_id="p2_t0",
                        page_number=2,
                        bbox=BoundingBox(0.05, 0.20, 0.90, 0.30),
                        column_count=4,
                        rows=[
                            LayoutTableRow(
                                row_index=0,
                                bbox=BoundingBox(0.05, 0.20, 0.90, 0.24),
                                cells=[
                                    LayoutTableCell("Audit Module", BoundingBox(0.05, 0.20, 0.30, 0.24), 0, 0),
                                    LayoutTableCell("1", BoundingBox(0.45, 0.20, 0.50, 0.24), 0, 1),
                                    LayoutTableCell("250.00", BoundingBox(0.60, 0.20, 0.70, 0.24), 0, 2),
                                    LayoutTableCell("250.00", BoundingBox(0.80, 0.20, 0.90, 0.24), 0, 3),
                                ],
                                text="Audit Module | 1 | 250.00 | 250.00",
                            )
                        ],
                    )
                ],
            ),
        ],
    )

    # Note: NO "--- Page N ---" markers in raw_text -> provenance MUST come from LayoutDocument
    raw_text = "Invoice Number: INV-LP-1\nVendor: Orion Systems\nAudit Module 1 250.00 250.00"
    res_p1 = ExtractionResult(
        field_name="vendor_name",
        extracted_value="Orion Systems",
        original_value="Orion Systems",
        confidence_score=0.80,
        is_validated=True,
    )
    res_tbl = ExtractionResult(
        field_name="line_items",
        extracted_value="1 record(s)",
        original_value="Audit Module 1 250.00 250.00",
        field_type="table",
        structured_value=[{"description": "Audit Module", "quantity": 1, "unit_price": 250.0, "line_total": 250.0}],
        confidence_score=0.82,
        is_validated=True,
    )

    ev_p1 = evidence_verifier.verify_extraction_result(res_p1, raw_text, layout_doc=layout_doc)
    ev_tbl = evidence_verifier.verify_extraction_result(res_tbl, raw_text, layout_doc=layout_doc)
    assert ev_p1.is_grounded and ev_p1.source_page == 1
    assert ev_tbl.is_grounded and ev_tbl.source_page == 2 and ev_tbl.match_source == "layout_table"

    # Single-page fallback & missing layout data never fail
    single_layout = LayoutDocument(total_pages=1, pages=[layout_doc.pages[0]], extraction_method="pymupdf")
    enriched = evidence_verifier.enrich_single_result(res_p1, raw_text, layout_doc=single_layout)
    assert enriched.source_page == 1
    assert 0.0 <= enriched.confidence_score <= 1.0


# =============================================================================
# D. Shared Validation & Post-Merge Reconciliation Tests
# =============================================================================


def test_shared_validators_across_all_categories_and_post_merge() -> None:
    # 1. Invoice post-merge arithmetic reconciliation (mismatch)
    inv_bad = [
        ExtractionResult(field_name="subtotal", extracted_value="100.00", original_value="100.00", confidence_score=0.90, is_validated=True),
        ExtractionResult(field_name="tax_amount", extracted_value="10.00", original_value="10.00", confidence_score=0.90, is_validated=True),
        ExtractionResult(field_name="total_amount", extracted_value="150.00", original_value="150.00", confidence_score=0.90, is_validated=True),
    ]
    rep_inv = shared_validator.validate("invoice", inv_bad)
    tot_inv = {r.field_name: r for r in rep_inv.results}["total_amount"]
    assert tot_inv.is_validated is False and tot_inv.needs_review is True
    assert len(rep_inv.errors) >= 1

    # 2. Receipt arithmetic reconciliation (pass)
    rcp_ok = [
        ExtractionResult(
            field_name="purchased_items",
            extracted_value="1 item",
            original_value="Coffee 2 5.00 10.00",
            field_type="table",
            structured_value=[{"item_name": "Coffee", "quantity": 2, "unit_price": 5.0, "item_total": 10.0}],
            confidence_score=0.88,
            is_validated=True,
        ),
        ExtractionResult(field_name="tax_amount", extracted_value="1.00", original_value="1.00", confidence_score=0.88, is_validated=True),
        ExtractionResult(field_name="total_amount", extracted_value="11.00", original_value="11.00", confidence_score=0.88, is_validated=True),
    ]
    rep_rcp = shared_validator.validate("receipt", rcp_ok)
    assert {r.field_name: r for r in rep_rcp.results}["total_amount"].is_validated is True

    # 3. Bank statement balance reconciliation (mismatch)
    bank_bad = [
        ExtractionResult(field_name="account_number", extracted_value="9988776655", original_value="9988776655", confidence_score=0.9, is_validated=True, is_sensitive=True),
        ExtractionResult(field_name="opening_balance", extracted_value="1000.00", original_value="1000.00", confidence_score=0.9, is_validated=True),
        ExtractionResult(field_name="total_credits", extracted_value="500.00", original_value="500.00", confidence_score=0.9, is_validated=True),
        ExtractionResult(field_name="total_debits", extracted_value="200.00", original_value="200.00", confidence_score=0.9, is_validated=True),
        ExtractionResult(field_name="closing_balance", extracted_value="999.00", original_value="999.00", confidence_score=0.9, is_validated=True),
    ]
    rep_bank = shared_validator.validate("bank_statement", bank_bad)
    by_bank = {r.field_name: r for r in rep_bank.results}
    assert by_bank["account_number"].extracted_value.startswith("****")
    assert by_bank["closing_balance"].is_validated is False

    # 4. Identity document expired + Legal document date precedence + Resume + Academic
    id_rep = shared_validator.validate(
        "identity_document",
        [
            ExtractionResult(field_name="date_of_birth", extracted_value="1990-01-01", original_value="1990-01-01", confidence_score=0.9, is_validated=True),
            ExtractionResult(field_name="issue_date", extracted_value="2015-01-01", original_value="2015-01-01", confidence_score=0.9, is_validated=True),
            ExtractionResult(field_name="expiry_date", extracted_value="2020-01-01", original_value="2020-01-01", confidence_score=0.9, is_validated=True),
        ],
    )
    assert {r.field_name: r for r in id_rep.results}["expiry_date"].is_validated is False

    legal_rep = shared_validator.validate(
        "legal_document",
        [
            ExtractionResult(field_name="effective_date", extracted_value="2026-06-01", original_value="2026-06-01", confidence_score=0.9, is_validated=True),
            ExtractionResult(field_name="expiry_date", extracted_value="2026-01-01", original_value="2026-01-01", confidence_score=0.9, is_validated=True),
        ],
    )
    assert {r.field_name: r for r in legal_rep.results}["expiry_date"].is_validated is False

    acad_rep = shared_validator.validate(
        "academic_certificate",
        [ExtractionResult(field_name="cgpa", extracted_value="12.5", original_value="12.5", confidence_score=0.9, is_validated=True)],
    )
    assert acad_rep.results[0].is_validated is False

    res_rep = shared_validator.validate(
        "resume",
        [ExtractionResult(field_name="email", extracted_value="bad-email", original_value="bad-email", confidence_score=0.9, is_validated=True)],
    )
    assert res_rep.results[0].is_validated is False


# =============================================================================
# E. Human Review, Re-Extraction, Workflow & API Integration Tests
# =============================================================================


def test_reextraction_preserves_edits_approvals_workflow_history_and_masking(
    db: Session, test_user: User, other_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = _create_synthetic_doc(
        db,
        test_user,
        raw_text=(
            "Invoice Number: INV-REVIEW-1\n"
            "Merchant Entity: Delta Corp\n"
            "Subtotal: $100.00\n"
            "Total Amount: $100.00\n"
            "Partial Deposit: $50.00\n"
        ),
        doc_type="invoice",
    )

    # 1. Initial rule-based extraction via API (backward compatibility: no mode param)
    headers = _auth_header(test_user)
    resp1 = client.post(f"/api/v1/documents/{doc.id}/extract", headers=headers)
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["executed_mode"] == "rule_based"
    assert body1["ai_invoked"] is False

    # Initialize workflow via Phase 10 service
    wf = workflow_service.execute_workflow(db, doc.id, test_user.id)
    assert wf is not None

    # Edit subtotal & approve invoice_number
    db.expire_all()
    fields = structured_extractor.get_extracted_fields(db, doc.id, test_user.id)[0]
    by_name = {f.field_name: f for f in fields}
    edited_field = review_service.update_field(
        db, doc.id, by_name["subtotal"].id, test_user.id, new_value="105.00"
    )
    approved_field = review_service.approve_field(
        db, doc.id, by_name["invoice_number"].id, test_user.id
    )
    assert edited_field.is_edited is True
    assert edited_field.original_value == "Subtotal: $100.00"
    assert approved_field.validation_message == "Approved by reviewer"

    # 2. Re-extract in hybrid mode (vendor_name missing triggers AI; conflicting total triggers review!)
    structured_extractor_mod = importlib.import_module("app.services.structured_extractor")
    monkeypatch.setattr(
        structured_extractor_mod,
        "get_settings",
        lambda: _enabled_settings(),
    )
    conflict_provider = FakeAIProvider(
        response_data={
            "invoice_number": "INV-CHANGED",
            "subtotal": 200.00,
            "vendor_name": "Delta Corp",
            "total_amount": 50.00,  # grounded at "Partial Deposit: $50.00", conflicts with rule 100.00
        }
    )
    fields2, duration2, ext2 = structured_extractor.extract_fields(
        db,
        doc.id,
        test_user.id,
        mode="hybrid",
        provider_override=conflict_provider,
    )
    assert isinstance(fields2, list) and isinstance(duration2, float) and ext2.id > 0

    by_name2 = {f.field_name: f for f in fields2}
    assert by_name2["subtotal"].field_value == "105.00"
    assert by_name2["subtotal"].is_edited is True
    assert by_name2["subtotal"].original_value == "Subtotal: $100.00"
    assert by_name2["invoice_number"].field_value == "INV-REVIEW-1"
    assert by_name2["invoice_number"].validation_message == "Approved by reviewer"
    assert by_name2["vendor_name"].field_value == "Delta Corp"
    assert by_name2["total_amount"].extraction_method == "hybrid_conflict"
    assert by_name2["total_amount"].is_validated is False

    db.expire_all()
    wf_after = workflow_service.get_workflow(db, doc.id, test_user.id)
    assert wf_after.workflow_status == "awaiting_review"
    assert wf_after.assigned_queue == "Human Review"
    _, history = workflow_service.get_workflow_history(db, doc.id, test_user.id)
    assert len(history) >= 2

    # 3. Lock workflow manually as approved & verify re-extraction preserves locked workflow!
    workflow_service.update_workflow(
        db, doc.id, test_user.id, workflow_status="approved", reason="Final approval"
    )
    structured_extractor.extract_fields(
        db,
        doc.id,
        test_user.id,
        mode="hybrid",
        provider_override=FakeAIProvider(available=False),
    )
    wf_locked = workflow_service.get_workflow(db, doc.id, test_user.id)
    assert wf_locked.workflow_status == "approved"
    assert wf_locked.is_manually_reviewed is True

    # 4. Tenant isolation check + AI disabled error check via HTTP
    monkeypatch.setattr(
        structured_extractor_mod,
        "get_settings",
        get_settings,
    )
    resp_unauth = client.post(f"/api/v1/documents/{doc.id}/extract", headers=_auth_header(other_user))
    assert resp_unauth.status_code == 404

    resp_ai_disabled = client.post(f"/api/v1/documents/{doc.id}/extract?mode=ai", headers=headers)
    assert resp_ai_disabled.status_code == 422
    assert resp_ai_disabled.json()["error"]["code"] == "AI_DISABLED"


# =============================================================================
# F. Security, Privacy & Sensitive Masking Tests
# =============================================================================


def test_external_ai_privacy_redaction_no_network_and_no_log_leakage(
    db: Session, test_user: User, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def _fail_http(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Real network call attempted when blocked or disabled!")

    monkeypatch.setattr(httpx.Client, "post", _fail_http)

    # 1. External provider blocked by default (AI_ALLOW_EXTERNAL_PROVIDERS=False)
    ext_provider = OpenAICompatibleProvider(
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        api_key="super-secret-sk-key-999",
        enabled=True,
    )
    assert classify_provider_locality(ext_provider) == "external"

    with pytest.raises(AIProviderError) as priv_exc:
        enforce_ai_privacy_policy(
            ext_provider,
            "Passport Number: X99887766\nAccount Number: 123456789012",
            category="identity_document",
            settings=_enabled_settings(AI_ALLOW_EXTERNAL_PROVIDERS=False),
        )
    assert priv_exc.value.error_code == "AI_EXTERNAL_TRANSMISSION_BLOCKED"
    assert "super-secret-sk-key-999" not in priv_exc.value.message

    # 2. When external opted in, input-side PII redaction scrubs sensitive numbers before sending
    captured_requests: list[AIExtractionRequest] = []
    fake_external = FakeAIProvider(
        name="openai",
        is_external=True,
        handler=lambda req: captured_requests.append(req) or {"full_name": "Alice Mercer"},
    )
    sensitive_text = (
        "Passport Number: AB9988776\n"
        "Account Number: 456789012345\n"
        "Holder Alice Mercer\n"
    )
    caplog.set_level(logging.INFO)
    out = hybrid_orchestrator.orchestrate(
        category="identity_document",
        raw_text=sensitive_text,
        mode="hybrid",
        provider=fake_external,
        app_settings=_enabled_settings(AI_ALLOW_EXTERNAL_PROVIDERS=True, AI_REDACT_PII_FOR_EXTERNAL=True),
    )
    assert len(captured_requests) == 1
    sent_text = captured_requests[0].source_text
    assert "AB9988776" not in sent_text
    assert "456789012345" not in sent_text
    assert "[REDACTED_ID]" in sent_text and "[REDACTED_ACCOUNT]" in sent_text

    # 3. Sensitive DB edit remains masked & logs never expose raw source text
    id_doc = _create_synthetic_doc(
        db,
        test_user,
        raw_text="Passport Document\nPassport No: Z1234567\nFull Name: Alice Mercer\nNationality: Canadian\n",
        doc_type="identity_document",
    )
    fields, _, _ = structured_extractor.extract_fields(db, id_doc.id, test_user.id)
    by_name = {f.field_name: f for f in fields}
    doc_num_field = by_name["document_number"]
    assert doc_num_field.is_sensitive is True
    assert "Z1234567" not in (doc_num_field.field_value or "")

    # Manual review edit on sensitive field keeps masking intact
    edited_sensitive = review_service.update_field(
        db, id_doc.id, doc_num_field.id, test_user.id, new_value="NEW99887766"
    )
    assert edited_sensitive.is_sensitive is True
    assert "NEW99887766" not in (edited_sensitive.field_value or "")
    assert edited_sensitive.field_value.endswith("7766")

    # Verify /status exposes non-secret AI state
    status_res = client.get("/status")
    assert status_res.status_code == 200
    assert status_res.json()["ai"]["enabled"] is False
    assert status_res.json()["ai"]["default_mode"] == "rule_based"

    # Ensure raw source text was not emitted into Python log output
    joined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "456789012345" not in joined_logs
    assert "NEW99887766" not in joined_logs
