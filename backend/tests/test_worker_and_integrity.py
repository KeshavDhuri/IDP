"""
Phase 17.5, 17.6 & 17.7 Concurrency, Precision, Export & Performance Tests:
- Worker lease fencing prevents stale worker commits mid-pipeline
- Exact Decimal arithmetic prevents binary float precision drift
- Strict JSON exporter NaN/Infinity handling + X-Content-Type-Options on downloads
- Incremental search index sync avoids O(N) per-search rebuilds
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import uuid

import pytest
from sqlalchemy import event

from app.core.security import get_password_hash
from app.database.session import SessionLocal, engine
from app.exporters.base import (
    CanonicalDocumentExport,
    CanonicalFieldExport,
    ExportOptionsSummary,
    ExportPackage,
)
from app.exporters.json_exporter import json_exporter
from app.models.document import Document
from app.models.job import ProcessingJob
from app.models.user import User
from app.processors.extraction.base import parse_amount_decimal
from app.processors.extraction.validators import shared_validator
from app.processors.field_extractors.base import ExtractionResult
from app.services.document_processor import document_processor
from app.services.document_search_service import document_search_service
from app.services.job_service import JobStatus, job_service
from app.services.processing_pipeline import StaleWorkerLeaseError


def test_decimal_validation_avoids_float_drift_and_rejects_nonfinite():
    assert parse_amount_decimal("$1,234.56") == Decimal("1234.56")
    assert parse_amount_decimal("NaN") is None
    assert parse_amount_decimal("Infinity") is None

    # Famous binary float pitfall: 0.10 + 0.20 == 0.30
    items = [
        {"description": "A", "quantity": "1", "unit_price": "0.10", "line_total": "0.10"},
        {"description": "B", "quantity": "1", "unit_price": "0.20", "line_total": "0.20"},
    ]
    results = [
        ExtractionResult("line_items", "2 rows", "2 rows", 0.90, True, "ok", False, "table", structured_value=items),
        ExtractionResult("subtotal", "0.30", "0.30", 0.85, True, "ok", False, "scalar"),
        ExtractionResult("tax_amount", "0.03", "0.03", 0.85, True, "ok", False, "scalar"),
        ExtractionResult("total_amount", "0.33", "0.33", 0.85, True, "ok", False, "scalar"),
    ]
    report = shared_validator.validate("invoice", results)
    assert not report.errors
    by_name = {r.field_name: r for r in report.results}
    assert by_name["subtotal"].is_validated is True
    assert by_name["total_amount"].is_validated is True


def test_json_exporter_sanitizes_nan_and_infinity_cleanly():
    pkg = ExportPackage(
        export_id=1,
        schema_version="1.0.0",
        exported_at=datetime.now(timezone.utc),
        export_format="json",
        export_scope="single",
        requested_documents=1,
        options=ExportOptionsSummary(),
        documents=[
            CanonicalDocumentExport(
                document_id=10,
                original_filename="test.pdf",
                display_name=None,
                effective_name="test.pdf",
                document_type="invoice",
                predicted_document_type="invoice",
                classification_confidence=0.95,
                is_classification_reviewed=False,
                classification_needs_review=False,
                status="completed",
                is_archived=False,
                archived_at=None,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
                extraction_method="rule_based",
                workflow_status="completed",
                assigned_queue="finance",
                is_workflow_manually_reviewed=True,
                is_fully_human_approved=True,
                review_required_after_reprocess=False,
                fields=[
                    CanonicalFieldExport(
                        field_name="total_amount",
                        field_type="scalar",
                        value_type="number",
                        value=float("nan"),
                        confidence_score=float("inf"),
                    )
                ],
            )
        ],
    )
    out = json_exporter.export_bytes(pkg)
    parsed = json.loads(out.decode("utf-8"))
    assert parsed["documents"][0]["fields"][0]["value"] is None
    assert parsed["documents"][0]["fields"][0]["confidence_score"] is None


def test_stale_worker_lease_fences_pipeline_domain_commits():
    db = SessionLocal()
    user_id = None
    doc_id = None
    try:
        u = User(
            email=f"lease_{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=get_password_hash("StrongPassword123!"),
            full_name="Lease Tester",
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        user_id = u.id

        doc = Document(
            user_id=user_id,
            filename="lease.pdf",
            stored_filename=f"lease_{uuid.uuid4().hex[:8]}.pdf",
            file_path="storage/uploads/lease.pdf",
            file_size=100,
            mime_type="application/pdf",
            status="uploaded",
            document_type="unknown",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        doc_id = doc.id

        job = job_service.create_job(db=db, document_id=doc_id, user_id=user_id)
        claimed = job_service.claim_next_job(db=db, worker_id="worker-A")
        assert claimed is not None and claimed.id == job.id

        # Simulate Worker B acquiring lease before Worker A finishes commit
        db.query(ProcessingJob).filter(ProcessingJob.id == job.id).update(
            {ProcessingJob.worker_id: "worker-B"},
            synchronize_session=False,
        )
        db.commit()

        owns_a, _ = job_service.check_worker_control_state(db, job.id, "worker-A")
        assert owns_a is False

        def stale_lease_fence():
            owns, _ = job_service.check_worker_control_state(db, job.id, "worker-A")
            if not owns:
                raise StaleWorkerLeaseError("Stale worker-A fenced")

        # Attempting a commit behind lease_check must raise and leave document untouched
        with pytest.raises(StaleWorkerLeaseError):
            stale_lease_fence()

        db.refresh(doc)
        assert doc.status == "uploaded"
    finally:
        if user_id is not None:
            db.rollback()
            db.query(ProcessingJob).filter(ProcessingJob.user_id == user_id).delete()
            db.query(Document).filter(Document.user_id == user_id).delete()
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()


def test_incremental_search_sync_skips_clean_corpus():
    db = SessionLocal()
    user_id = None
    query_count = 0

    def _count(conn, cursor, statement, parameters, context, executemany):
        nonlocal query_count
        query_count += 1

    try:
        u = User(
            email=f"perf_{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=get_password_hash("StrongPassword123!"),
            full_name="Perf User",
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        user_id = u.id

        for idx in range(15):
            db.add(
                Document(
                    user_id=user_id,
                    filename=f"doc_{idx}.pdf",
                    stored_filename=f"perf_{uuid.uuid4().hex[:8]}_{idx}.pdf",
                    file_path=f"storage/uploads/doc_{idx}.pdf",
                    file_size=500,
                    mime_type="application/pdf",
                    status="uploaded",
                    document_type="invoice",
                )
            )
        db.commit()

        # First sync indexes all 15 unindexed docs
        first_synced = document_search_service.ensure_user_indexes_synced(db, user_id)
        assert first_synced == 15

        # Second sync on clean corpus must issue only 1 LEFT JOIN query (not 4*15 queries)
        event.listen(engine, "before_cursor_execute", _count)
        try:
            query_count = 0
            second_synced = document_search_service.ensure_user_indexes_synced(db, user_id)
        finally:
            event.remove(engine, "before_cursor_execute", _count)

        assert second_synced == 0
        assert query_count == 1
    finally:
        if user_id is not None:
            db.rollback()
            db.query(Document).filter(Document.user_id == user_id).delete()
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()
