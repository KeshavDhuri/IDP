"""
Structured JSON Exporter (Phase 16).
Preserves native numeric/boolean types, nested arrays/objects, null values,
schema version metadata, quality warnings, and omission explanations.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import json
import math
from typing import Any, Dict, List


def _sanitize_json_payload(obj: Any) -> Any:
    """Recursively guarantees strict RFC-8259 JSON compatibility (no NaN/Infinity floats)."""
    if obj is None or isinstance(obj, (bool, str, int)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, Decimal):
        return float(obj) if obj.is_finite() else None
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, list):
        return [_sanitize_json_payload(item) for item in obj]
    if isinstance(obj, tuple):
        return [_sanitize_json_payload(item) for item in obj]
    if isinstance(obj, dict):
        return {str(k): _sanitize_json_payload(v) for k, v in obj.items()}
    return str(obj)

from app.exporters.base import BaseDataExporter, CanonicalDocumentExport, ExportPackage


def _iso(dt: Any) -> Any:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


class JSONDataExporter(BaseDataExporter):
    format_name = "json"
    media_type = "application/json; charset=utf-8"
    file_extension = "json"

    def _serialize_document(self, doc: CanonicalDocumentExport, pkg: ExportPackage) -> Dict[str, Any]:
        fields_payload: List[Dict[str, Any]] = []
        fields_map: Dict[str, Any] = {}

        for f in doc.fields:
            effective_nested = f.structured_value
            entry: Dict[str, Any] = {
                "field_name": f.field_name,
                "field_type": f.field_type,
                "value_type": f.value_type,
                "value": effective_nested if effective_nested is not None else f.value,
                "display_value": f.value,
                "is_sensitive": f.is_sensitive,
                "is_validated": f.is_validated,
                "is_edited": f.is_edited,
                "is_human_approved": f.is_human_approved,
                "needs_review": f.needs_review,
                "extraction_method": f.extraction_method,
            }
            if pkg.options.include_confidence:
                entry["confidence_score"] = f.confidence_score
            if pkg.options.include_evidence:
                entry["source_page"] = f.source_page
                entry["source_snippet"] = f.source_snippet
                entry["validation_message"] = f.validation_message

            fields_payload.append(entry)
            fields_map[f.field_name] = effective_nested if effective_nested is not None else f.value

        doc_obj: Dict[str, Any] = {
            "document_id": doc.document_id,
            "metadata": {
                "original_filename": doc.original_filename,
                "display_name": doc.display_name,
                "effective_name": doc.effective_name,
                "document_type": doc.document_type,
                "status": doc.status,
                "is_archived": doc.is_archived,
                "archived_at": _iso(doc.archived_at),
                "extraction_method": doc.extraction_method,
                "created_at": _iso(doc.created_at),
                "updated_at": _iso(doc.updated_at),
            },
            "classification": {
                "document_type": doc.document_type,
                "predicted_document_type": doc.predicted_document_type,
                "is_manually_reviewed": doc.is_classification_reviewed,
                "needs_review": doc.classification_needs_review,
            },
            "quality": {
                "is_fully_human_approved": doc.is_fully_human_approved,
                "review_required_after_reprocess": doc.review_required_after_reprocess,
                "warnings": list(doc.quality_warnings),
            },
            "structured_data": fields_map,
            "fields": fields_payload,
        }
        if pkg.options.include_confidence:
            doc_obj["classification"]["confidence_score"] = doc.classification_confidence

        if pkg.options.include_workflow:
            doc_obj["workflow"] = {
                "workflow_status": doc.workflow_status,
                "assigned_queue": doc.assigned_queue,
                "is_manually_reviewed": doc.is_workflow_manually_reviewed,
                "review_required_after_reprocess": doc.review_required_after_reprocess,
            }

        return doc_obj

    def serialize_dict(self, package: ExportPackage) -> Dict[str, Any]:
        return {
            "schema_version": package.schema_version,
            "export_id": package.export_id,
            "exported_at": _iso(package.exported_at),
            "format": package.export_format,
            "scope": package.export_scope,
            "privacy_notice": package.privacy_notice,
            "filters_applied": package.filters_applied,
            "options": {
                "approved_only": package.options.approved_only,
                "completed_workflows_only": package.options.completed_workflows_only,
                "validated_fields_only": package.options.validated_fields_only,
                "exclude_fields_needing_review": package.options.exclude_fields_needing_review,
                "include_confidence": package.options.include_confidence,
                "include_evidence": package.options.include_evidence,
                "include_workflow": package.options.include_workflow,
                "include_archived": package.options.include_archived,
                "selected_fields": package.options.selected_fields,
                "category": package.options.category,
            },
            "summary": {
                "requested_documents": package.requested_documents,
                "exported_documents": len(package.documents),
                "exported_records": package.total_expanded_records,
                "omitted_documents_count": len(package.omitted_documents),
            },
            "warnings": list(package.warnings),
            "omitted_documents": [
                {
                    "document_id": om.document_id,
                    "code": om.code,
                    "reason": om.reason,
                }
                for om in package.omitted_documents
            ],
            "documents": [self._serialize_document(doc, package) for doc in package.documents],
        }

    def export_bytes(self, package: ExportPackage) -> bytes:
        payload = _sanitize_json_payload(self.serialize_dict(package))
        return json.dumps(
            payload,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
            default=str,
        ).encode("utf-8")


json_exporter = JSONDataExporter()
