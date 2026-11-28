"""
Reporting Service.
Generates tenant-isolated, date-filtered downloadable CSV and PDF reports
from persisted analytics and document lifecycle records without exposing
raw extracted text or sensitive storage details.
"""
import csv
import io
import logging
from datetime import datetime
from typing import Dict, Iterator, List, Tuple
import fitz  # PyMuPDF
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ValidationException
from app.exporters.base import sanitize_spreadsheet_cell
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.models.workflow import DocumentWorkflow
from app.services.analytics_service import DateRangeFilter, _apply_date_bounds

logger = logging.getLogger("idp.services.report")
settings = get_settings()

SUPPORTED_REPORT_FORMATS = {"csv", "pdf"}
SUPPORTED_REPORT_TYPES = {
    "inventory": "Document Inventory Report",
    "processing": "Document Processing Report",
    "classification": "Classification Report",
    "workflows": "Workflow Summary Report",
    "reviews": "Human Review Report",
}

MAX_PDF_ROWS = 1000


class ReportService:
    """
    Produces streaming CSV and paginated PDF reports strictly scoped to the
    authenticated user and validated date range filters.
    """

    def validate_report_params(self, report_format: str, report_type: str) -> Tuple[str, str]:
        fmt = (report_format or "").strip().lower()
        rtype = (report_type or "inventory").strip().lower()

        if fmt not in SUPPORTED_REPORT_FORMATS:
            raise ValidationException(
                message=f"Unsupported export format '{report_format}'.",
                details={"allowed_formats": sorted(SUPPORTED_REPORT_FORMATS)},
            )
        if rtype not in SUPPORTED_REPORT_TYPES:
            raise ValidationException(
                message=f"Unsupported report_type '{report_type}'.",
                details={"allowed_report_types": sorted(SUPPORTED_REPORT_TYPES.keys())},
            )
        return fmt, rtype

    def _get_headers_for_report(self, report_type: str) -> List[str]:
        if report_type == "inventory":
            return [
                "Document ID",
                "Filename",
                "MIME Type",
                "Size (KB)",
                "OCR Status",
                "Category",
                "Confidence",
                "Workflow Status",
                "Assigned Queue",
                "Created At",
            ]
        if report_type == "processing":
            return [
                "Log ID",
                "Document ID",
                "Filename",
                "Stage",
                "Status",
                "Extraction Method",
                "Execution Time (ms)",
                "Message",
                "Timestamp",
            ]
        if report_type == "classification":
            return [
                "Document ID",
                "Filename",
                "Active Category",
                "Predicted Category",
                "Confidence",
                "Needs Review",
                "Manually Reviewed",
                "Matched Signals",
                "Updated At",
            ]
        if report_type == "workflows":
            return [
                "Workflow ID",
                "Document ID",
                "Filename",
                "Workflow Status",
                "Assigned Queue",
                "Manually Reviewed",
                "Routing Reason",
                "Created At",
                "Completed At",
            ]
        return [
            "Document ID",
            "Filename",
            "Workflow Status",
            "Total Fields",
            "Fields Needing Review",
            "Fields Edited",
            "Classification Reviewed",
            "Workflow Reviewed At",
        ]

    def _iter_report_rows(
        self,
        db: Session,
        user_id: int,
        report_type: str,
        date_filter: DateRangeFilter,
    ) -> Iterator[List[str]]:
        """Yields formatted row lists lazily via yield_per() to keep memory bounded."""
        if report_type == "inventory":
            query = (
                db.query(
                    Document.id,
                    Document.filename,
                    Document.mime_type,
                    Document.file_size,
                    Document.status,
                    Document.document_type,
                    Document.classification_confidence,
                    DocumentWorkflow.workflow_status,
                    DocumentWorkflow.assigned_queue,
                    Document.created_at,
                )
                .outerjoin(DocumentWorkflow, DocumentWorkflow.document_id == Document.id)
                .filter(
                    Document.user_id == user_id,
                    Document.is_archived.is_(False),
                    *_apply_date_bounds(Document.created_at, date_filter),
                )
                .order_by(Document.created_at.desc(), Document.id.desc())
                .yield_per(500)
            )
            for row in query:
                doc_id, fname, mime, fsize, status, dtype, conf, wf_st, wf_q, created_at = row
                yield [
                    str(doc_id),
                    fname,
                    mime,
                    f"{round((fsize or 0) / 1024.0, 2)}",
                    status,
                    dtype or "unknown",
                    f"{round(conf * 100, 1)}%" if conf is not None else "N/A",
                    wf_st or "unrouted",
                    wf_q or "Unassigned",
                    created_at.isoformat() if created_at else "",
                ]
            return

        if report_type == "processing":
            query = (
                db.query(
                    ProcessingLog.id,
                    ProcessingLog.document_id,
                    Document.filename,
                    ProcessingLog.stage,
                    ProcessingLog.status,
                    DocumentExtraction.extraction_method,
                    ProcessingLog.execution_time_ms,
                    ProcessingLog.message,
                    ProcessingLog.created_at,
                )
                .join(Document, Document.id == ProcessingLog.document_id)
                .outerjoin(DocumentExtraction, DocumentExtraction.document_id == Document.id)
                .filter(
                    Document.user_id == user_id,
                    Document.is_archived.is_(False),
                    ProcessingLog.stage == "document_processing",
                    *_apply_date_bounds(ProcessingLog.created_at, date_filter),
                )
                .order_by(ProcessingLog.created_at.desc(), ProcessingLog.id.desc())
                .yield_per(500)
            )
            for row in query:
                lid, doc_id, fname, stage, st, method, exec_ms, msg, ts = row
                yield [
                    str(lid),
                    str(doc_id),
                    fname,
                    stage,
                    st,
                    method or "N/A",
                    f"{round(exec_ms, 2)}" if exec_ms is not None else "N/A",
                    (msg or "").replace("\n", " "),
                    ts.isoformat() if ts else "",
                ]
            return

        if report_type == "classification":
            query = (
                db.query(
                    DocumentClassification.document_id,
                    Document.filename,
                    DocumentClassification.document_type,
                    DocumentClassification.predicted_document_type,
                    DocumentClassification.confidence_score,
                    DocumentClassification.needs_review,
                    DocumentClassification.is_manually_reviewed,
                    DocumentClassification.matched_keywords,
                    DocumentClassification.updated_at,
                )
                .join(Document, Document.id == DocumentClassification.document_id)
                .filter(
                    Document.user_id == user_id,
                    Document.is_archived.is_(False),
                    *_apply_date_bounds(DocumentClassification.created_at, date_filter),
                )
                .order_by(DocumentClassification.updated_at.desc())
                .yield_per(500)
            )
            for row in query:
                doc_id, fname, dtype, ptype, conf, nrev, mrev, kws, updated_at = row
                yield [
                    str(doc_id),
                    fname,
                    dtype,
                    ptype or dtype,
                    f"{round(conf * 100, 1)}%" if conf is not None else "N/A",
                    "Yes" if nrev else "No",
                    "Yes" if mrev else "No",
                    str(len(kws) if isinstance(kws, list) else 0),
                    updated_at.isoformat() if updated_at else "",
                ]
            return

        if report_type == "workflows":
            query = (
                db.query(
                    DocumentWorkflow.id,
                    DocumentWorkflow.document_id,
                    Document.filename,
                    DocumentWorkflow.workflow_status,
                    DocumentWorkflow.assigned_queue,
                    DocumentWorkflow.is_manually_reviewed,
                    DocumentWorkflow.routing_reason,
                    DocumentWorkflow.created_at,
                    DocumentWorkflow.completed_at,
                )
                .join(Document, Document.id == DocumentWorkflow.document_id)
                .filter(
                    DocumentWorkflow.user_id == user_id,
                    Document.is_archived.is_(False),
                    *_apply_date_bounds(DocumentWorkflow.created_at, date_filter),
                )
                .order_by(DocumentWorkflow.updated_at.desc(), DocumentWorkflow.id.desc())
                .yield_per(500)
            )
            for row in query:
                wf_id, doc_id, fname, st, q, mrev, reason, created_at, completed_at = row
                yield [
                    str(wf_id),
                    str(doc_id),
                    fname,
                    st,
                    q,
                    "Yes" if mrev else "No",
                    (reason or "").replace("\n", " "),
                    created_at.isoformat() if created_at else "",
                    completed_at.isoformat() if completed_at else "",
                ]
            return

        # reviews report
        threshold = settings.DEFAULT_CONFIDENCE_THRESHOLD
        needs_review_expr = or_(
            ExtractedField.is_validated.is_(False),
            and_(
                ExtractedField.confidence_score.isnot(None),
                ExtractedField.confidence_score < threshold,
            ),
        )
        field_stats_subq = (
            db.query(
                DocumentExtraction.document_id.label("doc_id"),
                func.count(ExtractedField.id).label("total_fields"),
                func.coalesce(func.sum(case((needs_review_expr, 1), else_=0)), 0).label("review_fields"),
                func.coalesce(func.sum(case((ExtractedField.is_edited.is_(True), 1), else_=0)), 0).label("edited_fields"),
            )
            .join(ExtractedField, ExtractedField.extraction_id == DocumentExtraction.id)
            .group_by(DocumentExtraction.document_id)
            .subquery()
        )
        query = (
            db.query(
                Document.id,
                Document.filename,
                DocumentWorkflow.workflow_status,
                func.coalesce(field_stats_subq.c.total_fields, 0),
                func.coalesce(field_stats_subq.c.review_fields, 0),
                func.coalesce(field_stats_subq.c.edited_fields, 0),
                DocumentClassification.is_manually_reviewed,
                DocumentWorkflow.reviewed_at,
            )
            .outerjoin(DocumentWorkflow, DocumentWorkflow.document_id == Document.id)
            .outerjoin(DocumentClassification, DocumentClassification.document_id == Document.id)
            .outerjoin(field_stats_subq, field_stats_subq.c.doc_id == Document.id)
            .filter(
                Document.user_id == user_id,
                Document.is_archived.is_(False),
                *_apply_date_bounds(Document.created_at, date_filter),
            )
            .order_by(Document.created_at.desc(), Document.id.desc())
            .yield_per(500)
        )
        for row in query:
            doc_id, fname, wf_st, tot_f, rev_f, ed_f, cls_rev, wf_rev_at = row
            yield [
                str(doc_id),
                fname,
                wf_st or "unrouted",
                str(int(tot_f or 0)),
                str(int(rev_f or 0)),
                str(int(ed_f or 0)),
                "Yes" if cls_rev else "No",
                wf_rev_at.isoformat() if wf_rev_at else "",
            ]

    def stream_csv(
        self,
        db: Session,
        user_id: int,
        report_type: str,
        date_filter: DateRangeFilter,
    ) -> Iterator[str]:
        """Streams RFC-4180 CSV output row-by-row with minimal memory footprint."""
        headers = self._get_headers_for_report(report_type)
        buffer = io.StringIO()
        writer = csv.writer(buffer)

        writer.writerow([sanitize_spreadsheet_cell(h, preserve_numbers=False) for h in headers])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)

        for row in self._iter_report_rows(db, user_id, report_type, date_filter):
            safe_row = [sanitize_spreadsheet_cell(cell, preserve_numbers=False) for cell in row]
            writer.writerow(safe_row)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

    def generate_pdf_bytes(
        self,
        db: Session,
        user_id: int,
        report_type: str,
        date_filter: DateRangeFilter,
    ) -> bytes:
        """Generates a clean paginated landscape A4 PDF report using PyMuPDF."""
        title = SUPPORTED_REPORT_TYPES[report_type]
        headers = self._get_headers_for_report(report_type)
        rows: List[List[str]] = []
        truncated = False
        for idx, row in enumerate(self._iter_report_rows(db, user_id, report_type, date_filter)):
            if idx >= MAX_PDF_ROWS:
                truncated = True
                break
            rows.append(row)

        pdf_doc = fitz.open()
        page_w, page_h = 842, 595  # A4 Landscape
        margin_x = 28
        usable_w = page_w - (margin_x * 2)
        col_count = len(headers)

        weight_map = {
            "inventory": [0.7, 1.8, 1.1, 0.7, 0.85, 1.1, 0.8, 1.05, 1.4, 1.25],
            "processing": [0.65, 0.7, 1.5, 1.2, 0.8, 1.1, 0.85, 2.2, 1.25],
            "classification": [0.75, 1.8, 1.2, 1.2, 0.8, 0.85, 0.95, 0.85, 1.25],
            "workflows": [0.7, 0.7, 1.6, 1.0, 1.4, 0.85, 2.3, 1.15, 1.15],
            "reviews": [0.8, 2.0, 1.2, 0.9, 1.1, 0.9, 1.1, 1.4],
        }
        weights = weight_map.get(report_type, [1.0] * col_count)
        total_w = sum(weights)
        col_widths = [usable_w * (w / total_w) for w in weights]
        col_offsets = []
        acc_x = float(margin_x)
        for cw in col_widths:
            col_offsets.append(acc_x)
            acc_x += cw

        def _clip(text_val: str, col_idx: int) -> str:
            cleaned = (text_val or "").strip()
            max_chars = max(8, int(col_widths[col_idx] / 4.2))
            if len(cleaned) <= max_chars:
                return cleaned
            return cleaned[: max_chars - 3] + "..."

        def _new_page(page_num: int) -> Tuple[fitz.Page, float]:
            p = pdf_doc.new_page(width=page_w, height=page_h)
            p.insert_text((margin_x, 34), f"IDP Platform - {title}", fontsize=14, fontname="helv", color=(0.07, 0.13, 0.25))
            range_desc = (
                f"{date_filter.start_iso[:10]} to {date_filter.end_iso[:10]}"
                if date_filter.start_iso and date_filter.end_iso
                else date_filter.range_preset.upper()
            )
            meta_line = (
                f"Range: {range_desc}  |  Total Records: {len(rows)}"
                f"{' (capped at 1000)' if truncated else ''}  |  "
                f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  Page {page_num}"
            )
            p.insert_text((margin_x, 52), meta_line, fontsize=8.5, fontname="helv", color=(0.35, 0.4, 0.48))
            p.draw_line(fitz.Point(margin_x, 60), fitz.Point(page_w - margin_x, 60), color=(0.75, 0.78, 0.84), width=0.8)

            # Column header row
            y_hdr = 78
            for c_idx, h_text in enumerate(headers):
                p.insert_text((col_offsets[c_idx], y_hdr), _clip(h_text, c_idx), fontsize=7.5, fontname="hebo", color=(0.12, 0.18, 0.30))
            p.draw_line(fitz.Point(margin_x, 84), fitz.Point(page_w - margin_x, 84), color=(0.55, 0.60, 0.70), width=0.8)
            return p, 100.0

        page_num = 1
        page, y = _new_page(page_num)

        if not rows:
            page.insert_text(
                (margin_x, y + 12),
                "No records matched the selected date range and report filters.",
                fontsize=10,
                fontname="helv",
                color=(0.35, 0.4, 0.48),
            )
        else:
            for row in rows:
                if y > page_h - 36:
                    page_num += 1
                    page, y = _new_page(page_num)

                for c_idx, cell in enumerate(row):
                    page.insert_text((col_offsets[c_idx], y), _clip(cell, c_idx), fontsize=7.2, fontname="helv", color=(0.15, 0.18, 0.24))
                y += 16

        pdf_bytes = pdf_doc.tobytes()
        pdf_doc.close()
        return pdf_bytes


# Singleton instance
report_service = ReportService()
