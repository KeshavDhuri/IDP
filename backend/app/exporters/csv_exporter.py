"""
Normalized Streaming CSV Exporter (Phase 16).
Produces UTF-8, RFC-4180 compliant flat field-and-record CSV output preserving
parent-child relationships (`record_scope`, `record_index`, `sub_key`) without ambiguous
concatenation, with spreadsheet formula-injection neutralization on untrusted text.
"""
from __future__ import annotations

import csv
import io
from typing import Any, Iterator, List

from app.exporters.base import (
    BaseDataExporter,
    CanonicalDocumentExport,
    CanonicalFieldExport,
    ExportPackage,
    sanitize_spreadsheet_cell,
)


def _format_csv_cell(value: Any) -> str:
    if value is None:
        return ""
    safe = sanitize_spreadsheet_cell(value, preserve_numbers=True)
    if isinstance(safe, bool):
        return "true" if safe else "false"
    return str(safe)


class CSVDataExporter(BaseDataExporter):
    format_name = "csv"
    media_type = "text/csv; charset=utf-8"
    file_extension = "csv"

    def _build_headers(self, package: ExportPackage) -> List[str]:
        headers = [
            "document_id",
            "document_name",
            "original_filename",
            "document_type",
            "status",
            "is_archived",
            "record_scope",
            "field_name",
            "record_index",
            "sub_key",
            "value",
            "value_type",
            "is_sensitive",
            "is_validated",
            "is_edited",
            "is_human_approved",
            "needs_review",
            "extraction_method",
        ]
        if package.options.include_confidence:
            headers.extend(["confidence_score", "classification_confidence"])
        if package.options.include_workflow:
            headers.extend(["workflow_status", "assigned_queue", "review_required_after_reprocess"])
        if package.options.include_evidence:
            headers.extend(["source_page", "source_snippet", "validation_message"])
        headers.append("quality_warnings")
        return headers

    def _base_doc_cols(self, doc: CanonicalDocumentExport) -> List[str]:
        return [
            str(doc.document_id),
            _format_csv_cell(doc.effective_name),
            _format_csv_cell(doc.original_filename),
            _format_csv_cell(doc.document_type),
            _format_csv_cell(doc.status),
            "true" if doc.is_archived else "false",
        ]

    def _tail_cols(
        self,
        doc: CanonicalDocumentExport,
        field_obj: CanonicalFieldExport | None,
        package: ExportPackage,
    ) -> List[str]:
        cols: List[str] = []
        if package.options.include_confidence:
            cols.append(
                str(field_obj.confidence_score)
                if field_obj and field_obj.confidence_score is not None
                else ""
            )
            cols.append(
                str(doc.classification_confidence)
                if doc.classification_confidence is not None
                else ""
            )
        if package.options.include_workflow:
            cols.append(_format_csv_cell(doc.workflow_status or ""))
            cols.append(_format_csv_cell(doc.assigned_queue or ""))
            cols.append("true" if doc.review_required_after_reprocess else "false")
        if package.options.include_evidence:
            cols.append(
                str(field_obj.source_page)
                if field_obj and field_obj.source_page is not None
                else ""
            )
            cols.append(_format_csv_cell(field_obj.source_snippet if field_obj else ""))
            cols.append(_format_csv_cell(field_obj.validation_message if field_obj else ""))
        cols.append(_format_csv_cell("; ".join(doc.quality_warnings)))
        return cols

    def _iter_doc_rows(self, doc: CanonicalDocumentExport, package: ExportPackage) -> Iterator[List[str]]:
        base = self._base_doc_cols(doc)
        if not doc.fields:
            yield [
                *base,
                "summary_no_fields",
                "",
                "",
                "",
                "",
                "",
                "false",
                "false",
                "true" if doc.is_fully_human_approved else "false",
                "true" if doc.review_required_after_reprocess else "false",
                _format_csv_cell(doc.extraction_method or ""),
                *self._tail_cols(doc, None, package),
            ]
            return

        for f in doc.fields:
            tail = self._tail_cols(doc, f, package)
            meta_flags = [
                "true" if f.is_sensitive else "false",
                "true" if f.is_validated else "false",
                "true" if f.is_edited else "false",
                "true" if f.is_human_approved else "false",
                "true" if f.needs_review else "false",
                _format_csv_cell(f.extraction_method),
            ]
            if isinstance(f.structured_value, list) and len(f.structured_value) > 0:
                for idx, item in enumerate(f.structured_value):
                    if isinstance(item, dict):
                        for sub_k, sub_v in item.items():
                            val_fmt = (
                                ", ".join(str(x) for x in sub_v)
                                if isinstance(sub_v, list)
                                else sub_v
                            )
                            yield [
                                *base,
                                "table_row",
                                _format_csv_cell(f.field_name),
                                str(idx),
                                _format_csv_cell(sub_k),
                                _format_csv_cell(val_fmt),
                                _format_csv_cell(f.value_type),
                                *meta_flags,
                                *tail,
                            ]
                    else:
                        yield [
                            *base,
                            "list_item",
                            _format_csv_cell(f.field_name),
                            str(idx),
                            "",
                            _format_csv_cell(item),
                            _format_csv_cell(f.value_type),
                            *meta_flags,
                            *tail,
                        ]
            else:
                yield [
                    *base,
                    "scalar",
                    _format_csv_cell(f.field_name),
                    "",
                    "",
                    _format_csv_cell(f.value),
                    _format_csv_cell(f.value_type),
                    *meta_flags,
                    *tail,
                ]

    def iter_csv_chunks(self, package: ExportPackage) -> Iterator[str]:
        """Yields UTF-8 CSV rows incrementally for bounded-memory streaming."""
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")

        writer.writerow(self._build_headers(package))
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)

        for doc in package.documents:
            for row in self._iter_doc_rows(doc, package):
                writer.writerow(row)
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate(0)

    def export_bytes(self, package: ExportPackage) -> bytes:
        return "".join(self.iter_csv_chunks(package)).encode("utf-8")


csv_exporter = CSVDataExporter()
