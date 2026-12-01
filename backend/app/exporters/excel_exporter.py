"""
Multi-Worksheet Excel (.xlsx) Exporter (Phase 16).
Generates genuine OpenXML `.xlsx` workbooks with typed numeric/date cells, styled
and frozen headers, readable column widths, normalized parent-child sheets linking
nested tables by `document_id` and `record_index`, and strict formula-injection safety.
"""
from __future__ import annotations

from datetime import date, datetime
import io
import re
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.exporters.base import (
    BaseDataExporter,
    CanonicalDocumentExport,
    EXCEL_MAX_CELL_CHARS,
    ExportPackage,
    ISO_DATE_RE,
    sanitize_spreadsheet_cell,
)
from app.processors.extraction.schemas_registry import get_extraction_schema

CATEGORY_SHEET_TITLES: Dict[str, str] = {
    "invoice": "Invoice Details",
    "receipt": "Receipt Details",
    "bank_statement": "Statement Summary",
    "resume": "Resume Summary",
    "identity_document": "Identity Details",
    "academic_certificate": "Academic Details",
    "legal_document": "Legal Details",
    "unknown": "General Fields",
}

NESTED_TABLE_SHEET_TITLES: Dict[str, str] = {
    "line_items": "Line Items",
    "purchased_items": "Purchased Items",
    "transactions": "Transactions",
    "work_experience": "Work Experience",
    "grades": "Academic Grades",
}

HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
HEADER_FONT = Font(bold=True, color="F8FAFC", size=10)
HEADER_ALIGN = Alignment(vertical="center", horizontal="left")


def _safe_excel_value(val: Any) -> Any:
    """
    Converts canonical export values safely for openpyxl cells:
    - True booleans and genuine numeric int/float stay native.
    - Exact ISO YYYY-MM-DD dates convert to `datetime.date` natively cleanly.
    - Untrusted strings are formula-escaped (`'`) and written as literal string (`data_type='s'`).
    """
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    if isinstance(val, date):
        return val
    if isinstance(val, list):
        val = ", ".join(str(x) for x in val)
    if isinstance(val, str):
        m = ISO_DATE_RE.fullmatch(val.strip())
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                pass
    return sanitize_spreadsheet_cell(val, preserve_numbers=False, max_len=EXCEL_MAX_CELL_CHARS)


def _write_cell(
    ws: Any,
    row_idx: int,
    col_idx: int,
    raw_value: Any,
    truncated_counter: Optional[List[int]] = None,
) -> int:
    safe_val = _safe_excel_value(raw_value)
    if truncated_counter is not None and isinstance(safe_val, str) and len(safe_val) >= EXCEL_MAX_CELL_CHARS:
        orig_str = ", ".join(str(x) for x in raw_value) if isinstance(raw_value, list) else str(raw_value or "")
        if len(orig_str.strip()) > EXCEL_MAX_CELL_CHARS:
            truncated_counter[0] += 1
    cell = ws.cell(row=row_idx, column=col_idx)
    if isinstance(safe_val, str):
        # Store strings explicitly as text (`data_type='s'`) so formulas never evaluate
        cell.value = safe_val
        cell.data_type = "s"
        return len(safe_val)
    cell.value = safe_val
    if isinstance(safe_val, date) and not isinstance(safe_val, datetime):
        cell.number_format = "YYYY-MM-DD"
    return len(str(safe_val)) if safe_val is not None else 0


def _append_styled_table(
    ws: Any,
    headers: List[str],
    rows: List[List[Any]],
    truncated_counter: Optional[List[int]] = None,
) -> None:
    col_widths = [len(h) for h in headers]
    for c_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=c_idx)
        cell.value = sanitize_spreadsheet_cell(h, preserve_numbers=False)
        cell.data_type = "s"
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN

    for r_offset, row_vals in enumerate(rows, start=2):
        for c_idx, val in enumerate(row_vals, start=1):
            w = _write_cell(ws, r_offset, c_idx, val, truncated_counter=truncated_counter)
            if w > col_widths[c_idx - 1]:
                col_widths[c_idx - 1] = w

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 22
    for c_idx, max_len in enumerate(col_widths, start=1):
        col_letter = ws.cell(row=1, column=c_idx).column_letter
        ws.column_dimensions[col_letter].width = max(12, min(48, max_len + 4))


def _unique_sheet_title(wb: Workbook, candidate: str) -> str:
    clean = re.sub(r"[:\\/?*\[\]]", " ", candidate).strip() or "Sheet"
    base = clean[:31]
    if base not in wb.sheetnames:
        return base
    i = 2
    while True:
        suffix = f"_{i}"
        trimmed = f"{base[: 31 - len(suffix)]}{suffix}"
        if trimmed not in wb.sheetnames:
            return trimmed
        i += 1


class ExcelDataExporter(BaseDataExporter):
    format_name = "xlsx"
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    file_extension = "xlsx"

    def build_workbook(self, package: ExportPackage) -> Workbook:
        wb = Workbook()
        truncated_cells = [0]

        # ------------------------------------------------------------------
        # 1. Parent Worksheet: Documents
        # ------------------------------------------------------------------
        ws_docs = wb.active
        ws_docs.title = "Documents"
        doc_headers = [
            "document_id",
            "display_name",
            "original_filename",
            "document_type",
            "predicted_document_type",
            "status",
            "is_archived",
            "extraction_method",
            "is_classification_reviewed",
            "is_fully_human_approved",
            "review_required_after_reprocess",
            "quality_warnings",
            "created_at",
            "updated_at",
        ]
        if package.options.include_confidence:
            doc_headers.insert(5, "classification_confidence")
        if package.options.include_workflow:
            doc_headers.extend(["workflow_status", "assigned_queue"])

        doc_rows: List[List[Any]] = []
        for doc in package.documents:
            row = [
                doc.document_id,
                doc.display_name,
                doc.original_filename,
                doc.document_type,
                doc.predicted_document_type,
                doc.status,
                doc.is_archived,
                doc.extraction_method,
                doc.is_classification_reviewed,
                doc.is_fully_human_approved,
                doc.review_required_after_reprocess,
                "; ".join(doc.quality_warnings) if doc.quality_warnings else None,
                doc.created_at.replace(tzinfo=None) if doc.created_at else None,
                doc.updated_at.replace(tzinfo=None) if doc.updated_at else None,
            ]
            if package.options.include_confidence:
                row.insert(5, doc.classification_confidence)
            if package.options.include_workflow:
                row.extend([doc.workflow_status, doc.assigned_queue])
            doc_rows.append(row)

        _append_styled_table(ws_docs, doc_headers, doc_rows, truncated_counter=truncated_cells)

        # ------------------------------------------------------------------
        # 2. Category-Specific Detail Sheet(s) (Wide Schema per Category)
        # ------------------------------------------------------------------
        docs_by_cat: Dict[str, List[CanonicalDocumentExport]] = {}
        for doc in package.documents:
            docs_by_cat.setdefault(doc.document_type or "unknown", []).append(doc)

        for cat, cat_docs in docs_by_cat.items():
            schema_spec = get_extraction_schema(cat)
            scalar_cols = [
                fname
                for fname, spec in schema_spec.fields.items()
                if spec.field_type == "scalar"
            ]
            # Include any extra non-nested fields found dynamically
            extra_scalar_cols: List[str] = []
            for d in cat_docs:
                for f in d.fields:
                    if f.field_type == "scalar" and f.field_name not in scalar_cols and f.field_name not in extra_scalar_cols:
                        extra_scalar_cols.append(f.field_name)

            allowed_set = set(package.options.selected_fields) if package.options.selected_fields else None
            all_scalar_cols = [
                c for c in (scalar_cols + extra_scalar_cols) if allowed_set is None or c in allowed_set
            ]
            if not all_scalar_cols:
                continue

            cat_title = _unique_sheet_title(wb, CATEGORY_SHEET_TITLES.get(cat, f"{cat.title()} Details"))
            ws_cat = wb.create_sheet(title=cat_title)
            cat_headers = ["document_id", "document_name", *all_scalar_cols]
            cat_rows: List[List[Any]] = []
            for d in cat_docs:
                fmap = {f.field_name: f.value for f in d.fields if f.field_type == "scalar"}
                cat_rows.append([d.document_id, d.effective_name, *(fmap.get(col) for col in all_scalar_cols)])
            _append_styled_table(ws_cat, cat_headers, cat_rows, truncated_counter=truncated_cells)

        # ------------------------------------------------------------------
        # 3. Nested Table Sheets & List Records (Linked via document_id & record_index)
        # ------------------------------------------------------------------
        table_buckets: Dict[str, List[Tuple[int, str, int, Dict[str, Any]]]] = {}
        list_rows: List[List[Any]] = []

        for doc in package.documents:
            for f in doc.fields:
                if not isinstance(f.structured_value, list) or not f.structured_value:
                    continue
                first_dict = next((x for x in f.structured_value if isinstance(x, dict)), None)
                if first_dict is not None:
                    bucket = table_buckets.setdefault(f.field_name, [])
                    for idx, row_obj in enumerate(f.structured_value):
                        if isinstance(row_obj, dict):
                            bucket.append((doc.document_id, doc.effective_name, idx, row_obj))
                else:
                    for idx, item_val in enumerate(f.structured_value):
                        list_rows.append([doc.document_id, doc.effective_name, f.field_name, idx, item_val])

        for field_name, items in table_buckets.items():
            # Preserve schema order when defined, plus any extra keys
            schema_keys: List[str] = []
            for doc in package.documents:
                spec = get_extraction_schema(doc.document_type).fields.get(field_name)
                if spec and spec.item_schema:
                    schema_keys = list(spec.item_schema.keys())
                    break
            dynamic_keys = list(schema_keys)
            for _, _, _, row_dict in items:
                for k in row_dict.keys():
                    if k not in dynamic_keys:
                        dynamic_keys.append(k)

            sheet_title = _unique_sheet_title(
                wb, NESTED_TABLE_SHEET_TITLES.get(field_name, field_name.replace("_", " ").title())
            )
            ws_tbl = wb.create_sheet(title=sheet_title)
            tbl_headers = ["document_id", "document_name", "record_index", *dynamic_keys]
            tbl_rows = [
                [
                    doc_id,
                    doc_name,
                    idx,
                    *(
                        ", ".join(str(x) for x in row_dict.get(k))
                        if isinstance(row_dict.get(k), list)
                        else row_dict.get(k)
                        for k in dynamic_keys
                    ),
                ]
                for doc_id, doc_name, idx, row_dict in items
            ]
            _append_styled_table(ws_tbl, tbl_headers, tbl_rows, truncated_counter=truncated_cells)

        if list_rows:
            ws_lists = wb.create_sheet(title=_unique_sheet_title(wb, "List Records"))
            _append_styled_table(
                ws_lists,
                ["document_id", "document_name", "field_name", "record_index", "value"],
                list_rows,
                truncated_counter=truncated_cells,
            )

        # ------------------------------------------------------------------
        # 4. Field Validation & Quality Audit Worksheet
        # ------------------------------------------------------------------
        ws_val = wb.create_sheet(title=_unique_sheet_title(wb, "Field Validation"))
        val_headers = [
            "document_id",
            "field_name",
            "field_type",
            "current_value",
            "value_type",
            "is_sensitive",
            "is_validated",
            "is_edited",
            "is_human_approved",
            "needs_review",
            "extraction_method",
        ]
        if package.options.include_confidence:
            val_headers.append("confidence_score")
        if package.options.include_evidence:
            val_headers.extend(["source_page", "source_snippet", "validation_message"])

        val_rows: List[List[Any]] = []
        for doc in package.documents:
            for f in doc.fields:
                vrow: List[Any] = [
                    doc.document_id,
                    f.field_name,
                    f.field_type,
                    f.value,
                    f.value_type,
                    f.is_sensitive,
                    f.is_validated,
                    f.is_edited,
                    f.is_human_approved,
                    f.needs_review,
                    f.extraction_method,
                ]
                if package.options.include_confidence:
                    vrow.append(f.confidence_score)
                if package.options.include_evidence:
                    vrow.extend([f.source_page, f.source_snippet, f.validation_message])
                val_rows.append(vrow)

        _append_styled_table(ws_val, val_headers, val_rows, truncated_counter=truncated_cells)

        if truncated_cells[0] > 0:
            trunc_notice = (
                f"Excel cell limit ({EXCEL_MAX_CELL_CHARS:,} characters) truncated {truncated_cells[0]} "
                f"field value(s); export as JSON or CSV for full lossless text."
            )
            if trunc_notice not in package.warnings:
                package.warnings.append(trunc_notice)

        # ------------------------------------------------------------------
        # 5. Export Metadata, Warnings & Omitted Documents Sheet
        # ------------------------------------------------------------------
        ws_meta = wb.create_sheet(title=_unique_sheet_title(wb, "Export Metadata"))
        meta_rows: List[List[Any]] = [
            ["schema_version", package.schema_version],
            ["export_id", package.export_id],
            ["exported_at", package.exported_at.replace(tzinfo=None) if package.exported_at else None],
            ["format", package.export_format],
            ["scope", package.export_scope],
            ["requested_documents", package.requested_documents],
            ["exported_documents", len(package.documents)],
            ["exported_records", package.total_expanded_records],
            ["omitted_documents_count", len(package.omitted_documents)],
            ["approved_only", package.options.approved_only],
            ["validated_fields_only", package.options.validated_fields_only],
            ["include_archived", package.options.include_archived],
            ["privacy_notice", package.privacy_notice],
        ]
        for w_idx, w_msg in enumerate(package.warnings, start=1):
            meta_rows.append([f"warning_{w_idx}", w_msg])
        for om in package.omitted_documents:
            meta_rows.append([f"omitted_doc_{om.document_id}", f"[{om.code}] {om.reason}"])

        _append_styled_table(ws_meta, ["property", "value"], meta_rows)
        return wb

    def export_bytes(self, package: ExportPackage) -> bytes:
        wb = self.build_workbook(package)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()


excel_exporter = ExcelDataExporter()
