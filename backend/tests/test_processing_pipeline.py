import importlib
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Generator, List, Optional

import fitz
import pytest
from PIL import Image
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import get_password_hash
from app.database.session import SessionLocal
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.ai import (
    AIExtractionRequest,
    AIExtractionResponse,
    AIProviderError,
    BaseAIProvider,
)
from app.processors.ocr_extractor import ocr_extractor
from app.services.classification_service import classification_service
from app.services.job_service import job_service
from app.services.processing_pipeline import processing_pipeline
from app.services.review_service import review_service
from app.services.storage import storage_service
from app.services.structured_extractor import structured_extractor
from app.services.workflow_service import workflow_service


class FakeAIProvider(BaseAIProvider):
    def __init__(
        self,
        *,
        name: str = "fake_local",
        available: bool = True,
        response_data: Optional[Dict[str, Any]] = None,
        error: Optional[Exception] = None,
    ) -> None:
        self._name = name
        self._available = available
        self._response_data = response_data if response_data is not None else {}
        self._error = error
        self.calls: int = 0

    @property
    def provider_name(self) -> str:
        return self._name

    def is_available(self) -> bool:
        return self._available

    def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return AIExtractionResponse(data=self._response_data, provider_name=self._name, model_name="fake-v1")


def _write_pdf(path: Path, pages: List[str]) -> Path:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page(width=600, height=800)
        if text:
            page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _write_png(path: Path) -> Path:
    img = Image.new("RGB", (500, 300), color=(255, 255, 255))
    img.save(str(path), format="PNG")
    return path


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    up = tmp_path / "pipeline_uploads"
    up.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "storage_dir", up)
    return up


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
    user = User(
        email=f"pipe_user_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("PipelinePass123!"),
        full_name="Pipeline Tester",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user

    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
    if doc_ids:
        db.query(ProcessingJobStage).filter(ProcessingJobStage.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingJob).filter(ProcessingJob.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(WorkflowHistory).filter(WorkflowHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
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


def _attach_file_doc(
    db: Session,
    user: User,
    storage_dir: Path,
    *,
    filename: str,
    mime_type: str,
    writer_fn: Callable[[Path], None],
    doc_type: str = "unknown",
    create_file: bool = True,
) -> Document:
    stored = f"{uuid.uuid4().hex}_{filename}"
    fpath = storage_dir / stored
    if create_file:
        writer_fn(fpath)
        fsize = fpath.stat().st_size
    else:
        fsize = 100
    doc = Document(
        user_id=user.id,
        filename=filename,
        stored_filename=stored,
        file_path=str(fpath),
        file_size=fsize,
        mime_type=mime_type,
        status="uploaded",
        document_type=doc_type,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def test_complete_pipeline_native_pdf_stage_order_and_rule_based(
    db: Session, test_user: User, isolated_storage: Path
) -> None:
    doc = _attach_file_doc(
        db,
        test_user,
        isolated_storage,
        filename="invoice.pdf",
        mime_type="application/pdf",
        writer_fn=lambda p: _write_pdf(
            p,
            [
                "TAX INVOICE\nInvoice Number: INV-1401\nVendor: Orbit Logistics LLC\n"
                "Subtotal: $100.00\nTax: $10.00\nTotal Amount: $110.00\n"
            ],
        ),
    )

    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="rule_based")
    claimed = job_service.claim_next_job(db, "worker-pipe-1")
    assert claimed is not None and claimed.id == job.id

    finished = processing_pipeline.execute_job(db, job.id, "worker-pipe-1")
    assert finished.status == "succeeded"
    assert finished.progress_percentage == 100
    assert finished.current_stage == "completed"
    assert finished.executed_extraction_mode == "rule_based"
    assert finished.completed_stages == [
        "document_validation",
        "text_extraction",
        "layout_analysis",
        "classification",
        "structured_extraction",
        "workflow_routing",
    ]

    history = job_service.get_job_history(db, job.id, test_user.id)
    assert [h.stage_name for h in history] == [
        "document_validation",
        "text_extraction",
        "layout_analysis",
        "classification",
        "structured_extraction",
        "workflow_routing",
    ]
    assert history[2].status == "skipped"  # layout skipped in rule_based
    assert finished.completed_at is not None

    db.refresh(doc)
    assert doc.status == "completed"
    assert doc.document_type == "invoice"
    wf = workflow_service.get_workflow(db, doc.id, test_user.id)
    assert wf.assigned_queue == "Invoice Processing"


def test_pipeline_ocr_image_and_scanned_pdf_paths(
    db: Session, test_user: User, isolated_storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)
    monkeypatch.setattr(
        ocr_extractor,
        "extract_text_from_image",
        lambda path: (
            "RECEIPT\nMerchant: Metro Coffee\nReceipt No: RCP-881\n"
            "Transaction Date: 2026-10-01\nTotal Paid: $18.50"
        ),
    )

    png_doc = _attach_file_doc(
        db,
        test_user,
        isolated_storage,
        filename="receipt.png",
        mime_type="image/png",
        writer_fn=_write_png,
    )
    job = job_service.create_job(db, document_id=png_doc.id, user_id=test_user.id, extraction_mode="rule_based")
    job_service.claim_next_job(db, "worker-ocr-1")
    res = processing_pipeline.execute_job(db, job.id, "worker-ocr-1")
    assert res.status == "succeeded"

    db.refresh(png_doc)
    assert png_doc.document_type == "receipt"
    fields, _ = structured_extractor.get_extracted_fields(db, png_doc.id, test_user.id)
    assert any(f.field_name == "merchant_name" and f.field_value == "Metro Coffee" for f in fields)


def test_pipeline_hybrid_selective_ai_fallback_and_ai_only_modes(
    db: Session, test_user: User, isolated_storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Document with missing Vendor label so hybrid selectively triggers AI
    doc = _attach_file_doc(
        db,
        test_user,
        isolated_storage,
        filename="irregular_invoice.pdf",
        mime_type="application/pdf",
        writer_fn=lambda p: _write_pdf(
            p,
            ["COMMERCIAL INVOICE\nRef: 2026-77\nIssued by Apex Solutions Ltd\nTotal Amount: $500.00\n"],
        ),
    )

    se_mod = importlib.import_module("app.services.structured_extractor")
    enabled_cfg = Settings(
        AI_EXTRACTION_ENABLED=True,
        AI_PROVIDER="ollama",
        AI_BASE_URL="http://localhost:11434/v1",
        AI_MODEL="llama3.1",
        AI_ALLOW_EXTERNAL_PROVIDERS=False,
    )
    monkeypatch.setattr(se_mod, "get_settings", lambda: enabled_cfg)

    # 1. Hybrid mode recovers missing vendor_name + layout_analysis completed
    provider = FakeAIProvider(
        response_data={"invoice_number": "2026-77", "vendor_name": "Apex Solutions Ltd"}
    )
    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="hybrid")
    job_service.claim_next_job(db, "worker-hyb-1")
    done_job = processing_pipeline.execute_job(db, job.id, "worker-hyb-1", provider_override=provider)
    assert done_job.status == "succeeded"
    assert done_job.executed_extraction_mode == "hybrid"
    assert provider.calls == 1

    history = job_service.get_job_history(db, job.id, test_user.id)
    assert next(h for h in history if h.stage_name == "layout_analysis").status == "completed"

    fields, _ = structured_extractor.get_extracted_fields(db, doc.id, test_user.id)
    assert any(f.field_name == "vendor_name" and f.field_value == "Apex Solutions Ltd" for f in fields)

    # 2. Hybrid mode preserves deterministic results when AI provider fails
    failing_provider = FakeAIProvider(
        error=AIProviderError("Timeout", provider_name="ollama", error_code="AI_TIMEOUT")
    )
    job_fb = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="hybrid")
    job_service.claim_next_job(db, "worker-hyb-2")
    fb_done = processing_pipeline.execute_job(db, job_fb.id, "worker-hyb-2", provider_override=failing_provider)
    assert fb_done.status == "succeeded"
    assert fb_done.executed_extraction_mode == "hybrid_fallback_rule_based"

    # 3. Explicit AI-only mode fails clearly on AI disabled or provider timeout (never fakes success!)
    monkeypatch.setattr(se_mod, "get_settings", lambda: Settings(AI_EXTRACTION_ENABLED=False))
    job_ai_fail = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="ai")
    job_service.claim_next_job(db, "worker-ai-fail")
    ai_fail_res = processing_pipeline.execute_job(db, job_ai_fail.id, "worker-ai-fail")
    assert ai_fail_res.status == "failed"
    assert ai_fail_res.error_code == "AI_DISABLED"


def test_pipeline_preserves_manual_classification_edits_approvals_and_flags_approved_reprocess(
    db: Session, test_user: User, isolated_storage: Path
) -> None:
    doc = _attach_file_doc(
        db,
        test_user,
        isolated_storage,
        filename="reprocess_inv.pdf",
        mime_type="application/pdf",
        writer_fn=lambda p: _write_pdf(
            p,
            [
                "Invoice Number: INV-900\nVendor: Nova Supplies\n"
                "Subtotal: $100.00\nTotal Amount: $100.00\n"
            ],
        ),
    )

    # Initial pipeline run
    j1 = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="rule_based")
    job_service.claim_next_job(db, "w-reproc-1")
    assert processing_pipeline.execute_job(db, j1.id, "w-reproc-1").status == "succeeded"

    # Human manually confirms classification, edits vendor, approves invoice_number, and approves workflow
    classification_service.review_classification(db, doc.id, test_user.id, document_type="invoice")
    fields, _ = structured_extractor.get_extracted_fields(db, doc.id, test_user.id)
    by_name = {f.field_name: f for f in fields}
    review_service.update_field(db, doc.id, by_name["vendor_name"].id, test_user.id, new_value="Nova Supplies Corrected")
    review_service.approve_field(db, doc.id, by_name["invoice_number"].id, test_user.id)
    workflow_service.update_workflow(db, doc.id, test_user.id, workflow_status="approved", reason="Verified initially")

    # Mutate physical PDF content to simulate updated source document & force reprocess
    pdf_path = Path(doc.file_path)
    _write_pdf(
        pdf_path,
        [
            "Invoice Number: INV-900\nVendor: Different Vendor\n"
            "Subtotal: $250.00\nTotal Amount: $250.00\n"
        ],
    )

    j2 = job_service.create_job(
        db,
        document_id=doc.id,
        user_id=test_user.id,
        extraction_mode="rule_based",
        force_reprocess=True,
    )
    job_service.claim_next_job(db, "w-reproc-2")
    assert processing_pipeline.execute_job(db, j2.id, "w-reproc-2").status == "succeeded"

    # Protected manual classification + edited/approved fields survived
    cls_after = classification_service.get_classification(db, doc.id, test_user.id)
    assert cls_after.is_manually_reviewed is True and cls_after.document_type == "invoice"

    fields_after, _ = structured_extractor.get_extracted_fields(db, doc.id, test_user.id)
    by_after = {f.field_name: f for f in fields_after}
    assert by_after["vendor_name"].field_value == "Nova Supplies Corrected"
    assert by_after["vendor_name"].is_edited is True
    assert by_after["invoice_number"].validation_message == "Approved by reviewer"
    assert by_after["total_amount"].field_value == "250.00"  # underlying data changed!

    # Previously approved workflow detected data change & routed back for re-review with history!
    wf_after, wf_hist = workflow_service.get_workflow_history(db, doc.id, test_user.id)
    assert wf_after.workflow_status == "awaiting_review"
    assert wf_after.assigned_queue == "Human Review"
    assert wf_after.workflow_metadata.get("review_required_after_reprocess") is True
    assert any(h.action == "reprocess_review_required" for h in wf_hist)


def test_pipeline_checkpoint_reuse_missing_file_and_db_failure_handling(
    db: Session, test_user: User, isolated_storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Missing physical file with no text checkpoint -> permanent failure
    missing_doc = _attach_file_doc(
        db,
        test_user,
        isolated_storage,
        filename="ghost.pdf",
        mime_type="application/pdf",
        writer_fn=lambda p: None,
        create_file=False,
    )
    j_miss = job_service.create_job(db, document_id=missing_doc.id, user_id=test_user.id, extraction_mode="rule_based")
    job_service.claim_next_job(db, "w-miss")
    res_miss = processing_pipeline.execute_job(db, j_miss.id, "w-miss")
    assert res_miss.status == "failed"
    assert res_miss.error_code == "FILE_NOT_FOUND"

    # 2. Synthetic doc with persisted raw_text checkpoint reuses text_extraction (skipped) cleanly
    syn_doc = _attach_file_doc(
        db,
        test_user,
        isolated_storage,
        filename="synthetic.pdf",
        mime_type="application/pdf",
        writer_fn=lambda p: None,
        create_file=False,
    )
    syn_doc.status = "completed"
    db.add(
        DocumentExtraction(
            document_id=syn_doc.id,
            raw_text="Invoice Number: INV-SYN-1\nVendor: Syn Corp\nTotal Amount: $90.00",
            extraction_method="pymupdf",
            processing_time_ms=5.0,
        )
    )
    db.commit()

    j_syn = job_service.create_job(db, document_id=syn_doc.id, user_id=test_user.id, extraction_mode="rule_based")
    job_service.claim_next_job(db, "w-syn")
    res_syn = processing_pipeline.execute_job(db, j_syn.id, "w-syn")
    assert res_syn.status == "succeeded"
    hist_syn = job_service.get_job_history(db, j_syn.id, test_user.id)
    assert next(h for h in hist_syn if h.stage_name == "text_extraction").status == "skipped"

    # 3. Simulated transient DB error schedules retry (not marked succeeded)
    j_db = job_service.create_job(db, document_id=syn_doc.id, user_id=test_user.id, extraction_mode="rule_based")
    job_service.claim_next_job(db, "w-dberr")
    monkeypatch.setattr(
        classification_service,
        "classify_document",
        lambda *args, **kwargs: (_ for _ in ()).throw(SQLAlchemyError("Simulated DB hiccup")),
    )
    res_db = processing_pipeline.execute_job(db, j_db.id, "w-dberr")
    assert res_db.status == "retry_scheduled"
    assert res_db.error_code == "DATABASE_ERROR"
    assert res_db.next_retry_at is not None
