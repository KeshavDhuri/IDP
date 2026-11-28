"""
Structured Data Export Service (Phase 16).

Orchestrates canonical extraction packaging across single, selected, filtered (Phase 15),
and category scopes with strict tenant isolation, active-job consistency guards,
human-review/reprocess quality checks, sensitive identifier masking, resource limits,
format serialization (CSV/JSON/XLSX), and metadata-only `ExportHistory` logging.
"""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import re
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AppException,
    ConflictException,
    ResourceNotFoundError,
    ValidationException,
)
from app.exporters import (
    CanonicalDocumentExport,
    CanonicalFieldExport,
    ExportOptionsSummary,
    ExportPackage,
    OmittedDocumentNotice,
    coerce_typed_scalar,
    csv_exporter,
    excel_exporter,
    json_exporter,
)
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.export import ExportHistory
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob
from app.models.workflow import DocumentWorkflow
from app.processors.classification import SUPPORTED_DOCUMENT_CATEGORIES
from app.processors.extraction import mask_sensitive_identifier
from app.processors.extraction.schemas_registry import EXTRACTION_SCHEMAS, get_extraction_schema
from app.schemas.data_export import ExportOptionsSchema, ExportRequest
from app.services.document_search_service import (
    INLINE_LABELED_SENSITIVE_RE,
    SENSITIVE_FIELD_NAMES,
    document_search_service,
    sanitize_text_for_search,
)
from app.processors.ai.privacy import redact_sensitive_text
from app.services.job_service import ACTIVE_JOB_STATUSES, utcnow_naive
from app.workflows import WorkflowStatus

logger = logging.getLogger("idp.services.export")
settings = get_settings()


def _redact_filename_for_export(raw_name: Optional[str]) -> str:
    """Scrubs potential sensitive identifiers (SSN, PAN, Aadhaar, card/account nos) from exported filenames."""
    text = (raw_name or "").strip()
    if not text:
        return "document"
    # Underscores are common in filenames and block \b word boundaries; normalize around standalone sensitive patterns
    cleaned = re.sub(r"(?<![A-Za-z0-9])\d{3}-\d{2}-\d{4}(?![A-Za-z0-9])", "REDACTED", text)
    cleaned = re.sub(r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])", "REDACTED", cleaned)
    cleaned = re.sub(r"(?<![A-Za-z0-9])\d{4}[ _-]\d{4}[ _-]\d{4}(?![A-Za-z0-9])", "REDACTED", cleaned)
    cleaned = re.sub(
        r"(?i)(?<![A-Za-z0-9])((?:passport|licen[cs]e|aadhaar|pan|ssn|tax[_ ]?id|national[_ ]?id|account|iban|card)[_:\-\s]*)([A-Z0-9*\-]{4,24})",
        r"\1REDACTED",
        cleaned,
    )
    cleaned, _ = redact_sensitive_text(cleaned)
    cleaned = cleaned.replace("[REDACTED_ID]", "REDACTED").replace("[REDACTED_SSN]", "REDACTED")
    cleaned = cleaned.replace("[REDACTED_CARD]", "REDACTED").replace("[REDACTED_ACCOUNT]", "REDACTED")
    return cleaned


def _safe_download_filename(scope: str, fmt: str, single_doc: Optional[Document] = None) -> str:
    """Produces a path-safe, privacy-sanitized ASCII-friendly Content-Disposition filename."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    if scope == "single" and single_doc is not None:
        raw_base = _redact_filename_for_export(single_doc.display_name or single_doc.filename or f"doc_{single_doc.id}")
        raw_stem = raw_base.rsplit(".", 1)[0]
        clean_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_stem).strip("._-")[:48] or f"document_{single_doc.id}"
        return f"idp_doc_{single_doc.id}_{clean_stem}_{ts}.{fmt}"
    clean_scope = re.sub(r"[^a-z0-9_]+", "_", scope.lower())
    return f"idp_structured_{clean_scope}_{ts}.{fmt}"


def _mask_nested_value(val: Any, *, parent_sensitive: bool = False) -> Any:
    """Recursively applies sensitive masking inside lists/dicts without altering non-sensitive values."""
    if val is None:
        return None
    if isinstance(val, list):
        return [_mask_nested_value(item, parent_sensitive=parent_sensitive) for item in val]
    if isinstance(val, dict):
        masked_dict: Dict[str, Any] = {}
        for k, v in val.items():
            key_lower = str(k).strip().lower()
            child_sensitive = parent_sensitive or (key_lower in SENSITIVE_FIELD_NAMES)
            if child_sensitive and v is not None and not isinstance(v, (dict, list)):
                s_val = str(v).strip()
                masked_dict[k] = s_val if s_val.startswith("*") else mask_sensitive_identifier(s_val)
            else:
                masked_dict[k] = _mask_nested_value(v, parent_sensitive=child_sensitive)
        return masked_dict
    if parent_sensitive and not isinstance(val, (bool,)):
        s_val = str(val).strip()
        return s_val if s_val.startswith("*") else mask_sensitive_identifier(s_val)
    return val


class DataExportService:
    """
    Coordinates canonical document packaging, privacy masking, audit logging,
    and multi-format serialization for CSV, JSON, and XLSX structured exports.
    """

    def get_capabilities(self) -> Dict[str, Any]:
        cfg = get_settings()
        category_fields = {
            cat: list(spec.fields.keys()) for cat, spec in EXTRACTION_SCHEMAS.items()
        }
        return {
            "schema_version": cfg.EXPORT_SCHEMA_VERSION,
            "formats": ["csv", "json", "xlsx"],
            "scopes": ["single", "selected", "filtered", "category"],
            "max_documents": int(cfg.EXPORT_MAX_DOCUMENTS),
            "max_records": int(cfg.EXPORT_MAX_RECORDS),
            "max_evidence_length": int(cfg.EXPORT_MAX_EVIDENCE_LENGTH),
            "categories": list(SUPPORTED_DOCUMENT_CATEGORIES),
            "category_fields": category_fields,
        }

    def list_history(
        self,
        db: Session,
        user_id: int,
        *,
        skip: int = 0,
        limit: int = 25,
    ) -> Tuple[List[ExportHistory], int]:
        if skip < 0:
            raise ValidationException(message="skip must be >= 0.")
        if limit < 1 or limit > 100:
            raise ValidationException(message="limit must be between 1 and 100.")
        query = db.query(ExportHistory).filter(ExportHistory.user_id == user_id)
        total = int(query.count() or 0)
        rows = (
            query.order_by(ExportHistory.created_at.desc(), ExportHistory.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return rows, total

    def _record_audit_history(
        self,
        db: Session,
        *,
        user_id: int,
        export_format: str,
        export_scope: str,
        status: str,
        requested_documents: int,
        exported_documents: int,
        exported_records: int,
        download_filename: Optional[str],
        options_summary: Dict[str, Any],
        failure_reason: Optional[str] = None,
    ) -> ExportHistory:
        now = utcnow_naive()
        entry = ExportHistory(
            user_id=user_id,
            export_format=export_format,
            export_scope=export_scope,
            status=status,
            requested_documents=requested_documents,
            exported_documents=exported_documents,
            exported_records=exported_records,
            download_filename=download_filename,
            failure_reason=failure_reason[:480] if failure_reason else None,
            options_summary=options_summary,
            completed_at=now,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry

    def _resolve_scope_documents(
        self,
        db: Session,
        user_id: int,
        request: ExportRequest,
    ) -> Tuple[List[Document], List[OmittedDocumentNotice], Dict[str, Any], int]:
        """
        Resolves owned target documents across `single`, `selected`, `filtered`, and `category`
        scopes without duplicating search/filter logic or disclosing cross-tenant IDs.
        Returns `(documents, omitted_notices, filters_applied, requested_count)`.
        """
        cfg = get_settings()
        max_docs = int(cfg.EXPORT_MAX_DOCUMENTS)
        include_archived = bool(request.options.include_archived)
        omitted: List[OmittedDocumentNotice] = []
        filters_applied: Dict[str, Any] = {}

        if request.scope == "single":
            if not request.document_id:
                raise ValidationException(message="document_id is required when scope='single'.")
            doc = (
                db.query(Document)
                .filter(Document.id == request.document_id, Document.user_id == user_id)
                .first()
            )
            if not doc:
                raise ResourceNotFoundError(resource_name="Document", resource_id=request.document_id)
            if doc.is_archived and not include_archived:
                raise ConflictException(
                    message=f"Document #{doc.id} is archived. Enable include_archived to export archived records.",
                    error_code="DOCUMENT_ARCHIVED",
                    details={"document_id": doc.id},
                )
            return [doc], [], {"document_id": doc.id, "include_archived": include_archived}, 1

        if request.scope == "selected":
            raw_ids = request.document_ids or []
            if not raw_ids:
                raise ValidationException(message="document_ids is required when scope='selected'.")
            dedup_ids: List[int] = []
            seen: Set[int] = set()
            for did in raw_ids:
                if did not in seen:
                    seen.add(did)
                    dedup_ids.append(did)

            if len(dedup_ids) > max_docs:
                raise ValidationException(
                    message=f"Selected export exceeds limit of {max_docs} unique documents (received {len(dedup_ids)}).",
                    details={"error_code": "EXPORT_LIMIT_EXCEEDED", "max_documents": max_docs, "requested": len(dedup_ids)},
                )

            owned_docs = (
                db.query(Document)
                .filter(Document.user_id == user_id, Document.id.in_(dedup_ids))
                .all()
            )
            by_id = {d.id: d for d in owned_docs}
            if not by_id:
                raise ResourceNotFoundError(resource_name="Document", resource_id=dedup_ids[0])

            selected_docs: List[Document] = []
            for did in dedup_ids:
                doc = by_id.get(did)
                if doc is None:
                    # Identical generic message for nonexistent vs unauthorized ID (prevents enumeration)
                    omitted.append(
                        OmittedDocumentNotice(
                            document_id=did,
                            code="NOT_FOUND",
                            reason="Document not found or inaccessible.",
                        )
                    )
                    continue
                if doc.is_archived and not include_archived:
                    omitted.append(
                        OmittedDocumentNotice(
                            document_id=did,
                            code="ARCHIVED",
                            reason="Document is archived and include_archived is false.",
                        )
                    )
                    continue
                selected_docs.append(doc)

            return (
                selected_docs,
                omitted,
                {"document_ids": dedup_ids, "include_archived": include_archived},
                len(dedup_ids),
            )

        if request.scope == "category":
            cat_val = (request.category or request.options.category or "").strip().lower()
            if not cat_val or cat_val not in SUPPORTED_DOCUMENT_CATEGORIES:
                raise ValidationException(
                    message=f"Unsupported or missing category '{request.category or request.options.category}'.",
                    details={"allowed_categories": list(SUPPORTED_DOCUMENT_CATEGORIES)},
                )
            search_res = document_search_service.search_documents(
                db=db,
                user_id=user_id,
                document_type=cat_val,
                archived="all" if include_archived else "active",
                skip=0,
                limit=100,
            )
            total = int(search_res["total"] or 0)
            if total > max_docs:
                raise ValidationException(
                    message=f"Matching category documents ({total}) exceed export limit ({max_docs}). Narrow filters first.",
                    details={"error_code": "EXPORT_LIMIT_EXCEEDED", "max_documents": max_docs, "matching": total},
                )
            docs = list(search_res["documents"])
            offset = len(docs)
            while offset < total:
                page = document_search_service.search_documents(
                    db=db,
                    user_id=user_id,
                    document_type=cat_val,
                    archived="all" if include_archived else "active",
                    skip=offset,
                    limit=100,
                )
                batch = list(page["documents"])
                if not batch:
                    break
                docs.extend(batch)
                offset += len(batch)
            return docs, [], {"category": cat_val, "include_archived": include_archived}, total

        # scope == "filtered": reuse Phase 15 search & filter service directly
        f = request.filters
        filter_kwargs: Dict[str, Any] = f.model_dump(exclude_none=True) if f else {}
        if request.options.category and "document_type" not in filter_kwargs:
            filter_kwargs["document_type"] = request.options.category.strip().lower()
        archived_mode = "all" if include_archived else "active"

        first_page = document_search_service.search_documents(
            db=db,
            user_id=user_id,
            archived=archived_mode,
            skip=0,
            limit=100,
            **filter_kwargs,
        )
        total = int(first_page["total"] or 0)
        if total > max_docs:
            raise ValidationException(
                message=f"Filtered documents ({total}) exceed export limit ({max_docs}). Narrow your filters.",
                details={"error_code": "EXPORT_LIMIT_EXCEEDED", "max_documents": max_docs, "matching": total},
            )
        docs = list(first_page["documents"])
        offset = len(docs)
        while offset < total:
            next_page = document_search_service.search_documents(
                db=db,
                user_id=user_id,
                archived=archived_mode,
                skip=offset,
                limit=100,
                **filter_kwargs,
            )
            batch = list(next_page["documents"])
            if not batch:
                break
            docs.extend(batch)
            offset += len(batch)
        filters_applied = {**filter_kwargs, "archived": archived_mode}
        return docs, [], filters_applied, total

    def build_export_package(
        self,
        db: Session,
        user_id: int,
        request: ExportRequest,
    ) -> ExportPackage:
        """
        Assembles an `ExportPackage` from a consistent batched DB read, enforcing
        ownership, active-job exclusion, review/validation filters, and PII masking.
        """
        cfg = get_settings()
        opts = request.options
        threshold = float(cfg.DEFAULT_CONFIDENCE_THRESHOLD)

        docs, omitted, filters_applied, requested_count = self._resolve_scope_documents(
            db, user_id, request
        )

        # Optional category narrowing on multi-doc scopes if provided in options
        if opts.category and request.scope in {"single", "selected"}:
            cat_filter = opts.category.strip().lower()
            if cat_filter not in SUPPORTED_DOCUMENT_CATEGORIES:
                raise ValidationException(
                    message=f"Unsupported category '{opts.category}'.",
                    details={"allowed_categories": list(SUPPORTED_DOCUMENT_CATEGORIES)},
                )
            kept_docs: List[Document] = []
            for d in docs:
                if (d.document_type or "unknown").lower() != cat_filter:
                    omitted.append(
                        OmittedDocumentNotice(
                            document_id=d.id,
                            code="CATEGORY_MISMATCH",
                            reason=f"Document category '{d.document_type}' excluded by category filter '{cat_filter}'.",
                        )
                    )
                else:
                    kept_docs.append(d)
            docs = kept_docs

        doc_ids = [d.id for d in docs]
        active_job_doc_ids: Set[int] = set()
        cls_by_doc: Dict[int, DocumentClassification] = {}
        wf_by_doc: Dict[int, DocumentWorkflow] = {}
        ext_by_doc: Dict[int, DocumentExtraction] = {}
        fields_by_ext: Dict[int, List[ExtractedField]] = {}

        if doc_ids:
            # 1. Check active Phase 14 jobs so partial in-flight runs are never exported
            active_rows = (
                db.query(ProcessingJob.document_id)
                .filter(
                    ProcessingJob.document_id.in_(doc_ids),
                    ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
                )
                .all()
            )
            active_job_doc_ids = {r[0] for r in active_rows}

            if request.scope == "single" and docs and docs[0].id in active_job_doc_ids:
                raise ConflictException(
                    message=f"Document #{docs[0].id} currently has an active background processing job; export waits until completion.",
                    error_code="ACTIVE_PROCESSING_JOB_CONFLICT",
                    details={"document_id": docs[0].id},
                )

            # 2. Batch-load classifications, workflows, latest extractions, and extracted fields (O(1) queries)
            for c in db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).all():
                cls_by_doc[c.document_id] = c
            for w in db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).all():
                wf_by_doc[w.document_id] = w

            max_ext_rows = (
                db.query(DocumentExtraction.document_id, func.max(DocumentExtraction.id))
                .filter(DocumentExtraction.document_id.in_(doc_ids))
                .group_by(DocumentExtraction.document_id)
                .all()
            )
            max_ext_ids = [r[1] for r in max_ext_rows if r[1] is not None]
            if max_ext_ids:
                for ext in db.query(DocumentExtraction).filter(DocumentExtraction.id.in_(max_ext_ids)).all():
                    ext_by_doc[ext.document_id] = ext
                all_fields = (
                    db.query(ExtractedField)
                    .filter(ExtractedField.extraction_id.in_(max_ext_ids))
                    .order_by(ExtractedField.id.asc())
                    .all()
                )
                for ef in all_fields:
                    fields_by_ext.setdefault(ef.extraction_id, []).append(ef)

        selected_field_set = set(opts.selected_fields) if opts.selected_fields else None
        canonical_docs: List[CanonicalDocumentExport] = []
        package_warnings: List[str] = []

        for doc in docs:
            if doc.id in active_job_doc_ids:
                notice = OmittedDocumentNotice(
                    document_id=doc.id,
                    code="ACTIVE_PROCESSING_JOB",
                    reason="Skipped because an active background processing job is still in progress.",
                )
                omitted.append(notice)
                package_warnings.append(f"Document #{doc.id} skipped: active background job in progress.")
                continue

            cls_rec = cls_by_doc.get(doc.id)
            wf_rec = wf_by_doc.get(doc.id)
            ext_rec = ext_by_doc.get(doc.id)

            wf_status = wf_rec.workflow_status if wf_rec else None
            wf_manual = bool(wf_rec.is_manually_reviewed) if wf_rec else False
            reprocess_flag = bool(
                wf_rec
                and isinstance(wf_rec.workflow_metadata, dict)
                and wf_rec.workflow_metadata.get("review_required_after_reprocess")
            )
            is_fully_human_approved = bool(
                wf_rec
                and not reprocess_flag
                and (
                    wf_status == WorkflowStatus.APPROVED.value
                    or (wf_status == WorkflowStatus.COMPLETED.value and wf_manual)
                )
            )

            if opts.approved_only and not is_fully_human_approved:
                reason = (
                    "Document was reprocessed after prior approval and requires re-review."
                    if reprocess_flag
                    else "Document has not received manual human approval."
                )
                omitted.append(
                    OmittedDocumentNotice(
                        document_id=doc.id,
                        code="REPROCESS_REVIEW_REQUIRED" if reprocess_flag else "NOT_HUMAN_APPROVED",
                        reason=reason,
                    )
                )
                continue

            if opts.completed_workflows_only and wf_status not in {
                WorkflowStatus.COMPLETED.value,
                WorkflowStatus.APPROVED.value,
            }:
                omitted.append(
                    OmittedDocumentNotice(
                        document_id=doc.id,
                        code="WORKFLOW_NOT_COMPLETED",
                        reason=f"Workflow status '{wf_status or 'unrouted'}' does not meet completed_workflows_only.",
                    )
                )
                continue

            doc_warnings: List[str] = []
            if reprocess_flag:
                doc_warnings.append("Reprocessed after prior approval; re-review required.")
            elif not is_fully_human_approved:
                doc_warnings.append("Not manually approved by a human reviewer.")
            if cls_rec and cls_rec.needs_review:
                doc_warnings.append("Classification confidence below threshold (needs review).")

            cat = (cls_rec.document_type if cls_rec else doc.document_type) or "unknown"
            cat_schema = get_extraction_schema(cat)
            schema_order = {fname: idx for idx, fname in enumerate(cat_schema.fields.keys())}

            raw_fields = list(fields_by_ext.get(ext_rec.id, [])) if ext_rec else []
            raw_fields.sort(key=lambda f: (schema_order.get(f.field_name, 10000), f.field_name, f.id))

            exported_fields: List[CanonicalFieldExport] = []
            has_low_conf = False
            has_unval = False

            for ef in raw_fields:
                fname_lower = (ef.field_name or "").strip().lower()
                if selected_field_set is not None and fname_lower not in selected_field_set:
                    continue

                f_needs_rev = (not ef.is_validated) or (
                    ef.confidence_score is not None and ef.confidence_score < threshold
                )
                if opts.validated_fields_only and not ef.is_validated:
                    continue
                if opts.exclude_fields_needing_review and f_needs_rev:
                    continue

                if not ef.is_validated:
                    has_unval = True
                if ef.confidence_score is not None and ef.confidence_score < threshold:
                    has_low_conf = True

                field_spec = cat_schema.fields.get(fname_lower)
                is_sens = bool(
                    ef.is_sensitive
                    or fname_lower in SENSITIVE_FIELD_NAMES
                    or (field_spec and field_spec.is_sensitive)
                    or (cat == "identity_document" and fname_lower == "document_number")
                )

                # Always export effective current value, never original_value; enforce masking
                curr_val = ef.field_value
                if is_sens and curr_val is not None:
                    curr_s = str(curr_val).strip()
                    curr_val = curr_s if curr_s.startswith("*") else mask_sensitive_identifier(curr_s)

                val_type = field_spec.value_type if field_spec else ef.field_type
                typed_scalar = coerce_typed_scalar(curr_val, val_type, is_sensitive=is_sens)

                struct_val = ef.structured_value
                if struct_val is not None:
                    struct_val = _mask_nested_value(struct_val, parent_sensitive=is_sens)

                safe_snippet: Optional[str] = None
                if opts.include_evidence:
                    if is_sens:
                        safe_snippet = "[REDACTED_EVIDENCE]"
                    elif ef.source_snippet:
                        max_ev = int(cfg.EXPORT_MAX_EVIDENCE_LENGTH)
                        safe_snippet = sanitize_text_for_search(ef.source_snippet)[:max_ev]

                exported_fields.append(
                    CanonicalFieldExport(
                        field_name=ef.field_name,
                        field_type=ef.field_type,
                        value_type=val_type,
                        value=typed_scalar,
                        structured_value=struct_val,
                        confidence_score=ef.confidence_score if opts.include_confidence else None,
                        is_validated=bool(ef.is_validated),
                        is_edited=bool(ef.is_edited),
                        is_human_approved=is_fully_human_approved and bool(ef.is_validated),
                        needs_review=f_needs_rev,
                        is_sensitive=is_sens,
                        extraction_method=ef.extraction_method or "rule_based",
                        source_page=ef.source_page if opts.include_evidence else None,
                        source_snippet=safe_snippet if opts.include_evidence else None,
                        validation_message=ef.validation_message if opts.include_evidence else None,
                    )
                )

            if has_unval:
                doc_warnings.append("Contains unvalidated fields.")
            if has_low_conf:
                doc_warnings.append("Contains low-confidence fields.")

            for w_msg in doc_warnings:
                tagged = f"Doc #{doc.id}: {w_msg}"
                if tagged not in package_warnings:
                    package_warnings.append(tagged)

            safe_orig_name = _redact_filename_for_export(doc.filename)
            safe_disp_name = _redact_filename_for_export(doc.display_name) if doc.display_name else None
            safe_eff_name = safe_disp_name or safe_orig_name

            canonical_docs.append(
                CanonicalDocumentExport(
                    document_id=doc.id,
                    original_filename=safe_orig_name,
                    display_name=safe_disp_name,
                    effective_name=safe_eff_name,
                    document_type=cat,
                    predicted_document_type=cls_rec.predicted_document_type if cls_rec else None,
                    classification_confidence=(
                        (cls_rec.confidence_score if cls_rec else doc.classification_confidence)
                        if opts.include_confidence
                        else None
                    ),
                    is_classification_reviewed=bool(cls_rec.is_manually_reviewed) if cls_rec else False,
                    classification_needs_review=cls_rec.needs_review if cls_rec else None,
                    status=doc.status,
                    is_archived=bool(doc.is_archived),
                    archived_at=doc.archived_at,
                    created_at=doc.created_at,
                    updated_at=doc.updated_at,
                    extraction_method=ext_rec.extraction_method if ext_rec else None,
                    workflow_status=wf_status if opts.include_workflow else None,
                    assigned_queue=(wf_rec.assigned_queue if wf_rec else None) if opts.include_workflow else None,
                    is_workflow_manually_reviewed=wf_manual if opts.include_workflow else False,
                    is_fully_human_approved=is_fully_human_approved,
                    review_required_after_reprocess=reprocess_flag,
                    quality_warnings=doc_warnings,
                    fields=exported_fields,
                )
            )

        pkg = ExportPackage(
            export_id=None,
            schema_version=cfg.EXPORT_SCHEMA_VERSION,
            exported_at=datetime.now(timezone.utc),
            export_format=request.format,
            export_scope=request.scope,
            requested_documents=requested_count,
            documents=canonical_docs,
            omitted_documents=omitted,
            warnings=package_warnings,
            options=ExportOptionsSummary(
                include_confidence=opts.include_confidence,
                include_evidence=opts.include_evidence,
                include_workflow=opts.include_workflow,
                approved_only=opts.approved_only,
                completed_workflows_only=opts.completed_workflows_only,
                validated_fields_only=opts.validated_fields_only,
                exclude_fields_needing_review=opts.exclude_fields_needing_review,
                include_archived=opts.include_archived,
                selected_fields=opts.selected_fields,
                category=opts.category or request.category,
            ),
            filters_applied=filters_applied,
        )

        # Enforce hard expanded-record ceiling cleanly without silent truncation
        if pkg.total_expanded_records > int(cfg.EXPORT_MAX_RECORDS):
            raise ValidationException(
                message=(
                    f"Expanded export record count ({pkg.total_expanded_records}) exceeds limit "
                    f"of {cfg.EXPORT_MAX_RECORDS}. Narrow document count or selected fields."
                ),
                details={
                    "error_code": "EXPORT_RECORD_LIMIT_EXCEEDED",
                    "max_records": int(cfg.EXPORT_MAX_RECORDS),
                    "expanded_records": pkg.total_expanded_records,
                },
            )

        # Post-read consistency guard: abort if an active background job started mid-read on single scope
        if request.scope == "single" and docs:
            mid_active = (
                db.query(ProcessingJob.id)
                .filter(
                    ProcessingJob.document_id == docs[0].id,
                    ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
                )
                .first()
            )
            if mid_active is not None:
                raise ConflictException(
                    message=f"Document #{docs[0].id} started processing during export; please retry after completion.",
                    error_code="ACTIVE_PROCESSING_JOB_CONFLICT",
                    details={"document_id": docs[0].id},
                )

        single_doc = docs[0] if request.scope == "single" and docs else None
        pkg._suggested_filename = _safe_download_filename(request.scope, request.format, single_doc)  # type: ignore[attr-defined]
        return pkg

    def execute_export(
        self,
        db: Session,
        user_id: int,
        request: ExportRequest,
    ) -> Dict[str, Any]:
        """
        Executes export end-to-end, enforces total byte-size caps before delivery,
        records audit `ExportHistory` safely on both success and failure, and returns
        payload/streaming metadata without retaining temp files.
        """
        cfg = get_settings()
        max_bytes = int(cfg.EXPORT_MAX_BYTES)
        options_summary = request.options.model_dump(exclude_none=True)
        try:
            pkg = self.build_export_package(db, user_id, request)
            filename: str = getattr(
                pkg, "_suggested_filename", _safe_download_filename(request.scope, request.format)
            )

            if request.format == "csv":
                exporter = csv_exporter
                # Enforce bounded memory/byte cap before committing audit record or streaming
                bounded_chunks: List[str] = []
                total_bytes = 0
                for chunk in csv_exporter.iter_csv_chunks(pkg):
                    chunk_len = len(chunk.encode("utf-8"))
                    total_bytes += chunk_len
                    if total_bytes > max_bytes:
                        raise ValidationException(
                            message=f"Export byte size exceeds limit of {max_bytes} bytes.",
                            details={"error_code": "EXPORT_BYTE_LIMIT_EXCEEDED", "max_bytes": max_bytes},
                        )
                    bounded_chunks.append(chunk)
                stream_iter: Optional[Iterator[str]] = iter(bounded_chunks)
                content_bytes: Optional[bytes] = None
            elif request.format == "json":
                exporter = json_exporter
                stream_iter = None
                content_bytes = json_exporter.export_bytes(pkg)
                if len(content_bytes) > max_bytes:
                    raise ValidationException(
                        message=f"Export byte size ({len(content_bytes)}) exceeds limit of {max_bytes} bytes.",
                        details={"error_code": "EXPORT_BYTE_LIMIT_EXCEEDED", "max_bytes": max_bytes},
                    )
            else:
                exporter = excel_exporter
                stream_iter = None
                content_bytes = excel_exporter.export_bytes(pkg)
                if len(content_bytes) > max_bytes:
                    raise ValidationException(
                        message=f"Export byte size ({len(content_bytes)}) exceeds limit of {max_bytes} bytes.",
                        details={"error_code": "EXPORT_BYTE_LIMIT_EXCEEDED", "max_bytes": max_bytes},
                    )

            audit_status = "completed" if len(pkg.documents) > 0 else "empty"
            history = self._record_audit_history(
                db,
                user_id=user_id,
                export_format=request.format,
                export_scope=request.scope,
                status=audit_status,
                requested_documents=pkg.requested_documents,
                exported_documents=len(pkg.documents),
                exported_records=pkg.total_expanded_records,
                download_filename=filename,
                options_summary=options_summary,
            )
            pkg.export_id = history.id

            logger.info(
                "Structured export #%d completed (user_id=%d, format=%s, scope=%s, docs=%d, records=%d)",
                history.id,
                user_id,
                request.format,
                request.scope,
                len(pkg.documents),
                pkg.total_expanded_records,
            )
            return {
                "export_id": history.id,
                "filename": filename,
                "media_type": exporter.media_type,
                "stream_iter": stream_iter,
                "content_bytes": content_bytes,
                "exported_documents": len(pkg.documents),
                "exported_records": pkg.total_expanded_records,
                "omitted_count": len(pkg.omitted_documents),
                "warnings_count": len(pkg.warnings),
            }
        except AppException as app_exc:
            db.rollback()
            try:
                self._record_audit_history(
                    db,
                    user_id=user_id,
                    export_format=request.format,
                    export_scope=request.scope,
                    status="failed",
                    requested_documents=(
                        1
                        if request.scope == "single"
                        else len(request.document_ids or [])
                    ),
                    exported_documents=0,
                    exported_records=0,
                    download_filename=None,
                    options_summary=options_summary,
                    failure_reason=f"{app_exc.error_code}: {app_exc.message}",
                )
            except Exception:
                db.rollback()
            raise app_exc
        except Exception as exc:
            db.rollback()
            try:
                self._record_audit_history(
                    db,
                    user_id=user_id,
                    export_format=request.format,
                    export_scope=request.scope,
                    status="failed",
                    requested_documents=0,
                    exported_documents=0,
                    exported_records=0,
                    download_filename=None,
                    options_summary=options_summary,
                    failure_reason=f"EXPORT_ERROR: {type(exc).__name__}",
                )
            except Exception:
                db.rollback()
            raise


data_export_service = DataExportService()
