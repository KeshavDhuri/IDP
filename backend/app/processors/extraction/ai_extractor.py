"""
AI-Powered Structured Extraction Engine (Phase 13.3).
Uses BaseAIProvider and CategorySchemaSpec to extract structured fields,
rigorously verify source-text grounding, validate field types, mask sensitive
identifiers, and produce ExtractionResult objects without touching production pipelines.
"""
import logging
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.processors.ai.base import (
    AIExtractionRequest,
    AIProviderError,
    BaseAIProvider,
)
from app.processors.extraction.base import (
    BaseDocumentExtractor,
    extract_enclosing_line,
    is_instruction_payload_value,
    is_instruction_tainted_text,
    locate_source_page,
    make_snippet,
    mask_sensitive_identifier,
    parse_date_iso,
)
from app.processors.extraction.schemas_registry import (
    CategorySchemaSpec,
    FieldSchemaSpec,
    get_extraction_schema,
)
from app.processors.field_extractors.base import ExtractionResult

logger = logging.getLogger("idp.processors.extraction.ai_extractor")

# Context keywords used to guard labeled dates against matching unrelated dates in the document
DATE_CONTEXT_HINTS: Dict[str, Tuple[str, ...]] = {
    "invoice_date": ("invoice", "issued", "dated"),
    "due_date": ("due", "payment", "pay by", "maturity"),
    "transaction_date": ("transaction", "date", "purchased", "paid"),
    "date_of_birth": ("birth", "dob", "d.o.b"),
    "issue_date": ("issue", "issued"),
    "expiry_date": ("expir", "valid thru", "valid until", "termination"),
    "effective_date": ("effective", "commence", "as of"),
    "execution_date": ("execut", "signed"),
}

DATE_CANDIDATE_RE = re.compile(
    r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|"
    r"[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4})\b"
)


class AIExtractionEngine(BaseDocumentExtractor):
    """
    Category-aware AI structured extractor using an injected BaseAIProvider.
    Remains isolated from Phase 12 deterministic extractors until Phase 13.5.
    """

    def __init__(
        self,
        provider: BaseAIProvider,
        category: str = "unknown",
        *,
        reject_ungrounded: bool = False,
    ) -> None:
        if provider is None:
            raise ValueError("AIExtractionEngine requires a non-null BaseAIProvider instance.")
        self._provider = provider
        self.category = (category or "unknown").strip().lower()
        self._reject_ungrounded = reject_ungrounded
        method_suffix = re.sub(r"[^a-z0-9_]+", "_", provider.provider_name.lower()).strip("_") or "provider"
        self.extraction_method = f"ai_{method_suffix}"[:50]

    @property
    def provider(self) -> BaseAIProvider:
        return self._provider

    def _normalize_whitespace(self, text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()

    def _ground_scalar_string(self, raw_text: str, value: str) -> Optional[Tuple[int, int]]:
        """
        Verifies whether a scalar string appears in raw_text with conservative
        boundaries so short tokens do not trivially match unrelated substrings.
        """
        needle = self._normalize_whitespace(value)
        if not needle or is_instruction_payload_value(needle):
            return None

        # Direct case-insensitive match when exact characters exist outside instruction lines
        pattern_parts = [re.escape(part) for part in needle.split(" ")]
        flex_pattern = r"\s+".join(pattern_parts)
        if len(needle) <= 8 and needle.isalnum():
            flex_pattern = rf"(?<![A-Za-z0-9]){flex_pattern}(?![A-Za-z0-9])"

        for m in re.finditer(flex_pattern, raw_text, re.IGNORECASE):
            if is_instruction_tainted_text(extract_enclosing_line(raw_text, m.start(), m.end())):
                continue
            return m.start(), m.end()
        return None

    def _ground_number(self, raw_text: str, value: float, is_int: bool = False) -> Optional[Tuple[int, int]]:
        """Verifies numeric value as a standalone numeric token (supporting commas and .00)."""
        if is_int:
            num_str = str(int(value))
            pat = re.compile(rf"(?<!\d){re.escape(num_str)}(?!\d)")
            for m in pat.finditer(raw_text):
                if not is_instruction_tainted_text(extract_enclosing_line(raw_text, m.start(), m.end())):
                    return m.start(), m.end()
            return None

        candidates = []
        if float(value).is_integer():
            int_part = int(value)
            candidates.extend([
                f"{int_part:,}.00",
                f"{int_part}.00",
                f"{int_part:,}.0",
                f"{int_part}.0",
                f"{int_part:,}",
                f"{int_part}",
            ])
        else:
            dec_2 = f"{value:.2f}"
            dec_raw = f"{value:g}"
            int_p, frac_p = dec_2.split(".")
            candidates.extend([
                f"{int(int_p):,}.{frac_p}",
                dec_2,
                dec_raw,
            ])

        for cand in candidates:
            pat = re.compile(rf"(?<![\d.]){re.escape(cand)}(?![\d.])")
            for m in pat.finditer(raw_text):
                if not is_instruction_tainted_text(extract_enclosing_line(raw_text, m.start(), m.end())):
                    return m.start(), m.end()
        return None

    def _ground_date(
        self,
        raw_text: str,
        field_name: str,
        value: str,
    ) -> Tuple[Optional[date], Optional[Tuple[int, int]], bool]:
        """
        Parses value into a date and checks raw_text for matching date tokens.
        For labeled date fields (e.g., due_date, expiry_date), verifies nearby context hints
        when multiple dates exist so unrelated dates are not accepted blindly.
        Returns (parsed_date, match_span, context_confirmed).
        """
        target_date = parse_date_iso(value)
        if target_date is None:
            return None, None, False

        matching_spans: List[Tuple[int, int]] = []
        all_date_spans = [
            m for m in DATE_CANDIDATE_RE.finditer(raw_text)
            if not is_instruction_tainted_text(extract_enclosing_line(raw_text, m.start(), m.end()))
        ]
        for m in all_date_spans:
            parsed = parse_date_iso(m.group(0))
            if parsed == target_date:
                matching_spans.append((m.start(), m.end()))

        if not matching_spans:
            return target_date, None, False

        hints = DATE_CONTEXT_HINTS.get(field_name)
        if not hints or len(all_date_spans) == 1:
            return target_date, matching_spans[0], True

        for start, end in matching_spans:
            window = raw_text[max(0, start - 90) : min(len(raw_text), end + 30)].lower()
            if any(h in window for h in hints):
                return target_date, (start, end), True

        # Date exists in text, but without matching label context among multiple dates
        return target_date, None, False

    def _validate_and_ground_scalar(
        self,
        raw_text: str,
        spec: FieldSchemaSpec,
        raw_value: Any,
    ) -> Optional[ExtractionResult]:
        if raw_value is None:
            return None

        if isinstance(raw_value, (dict, list, bool)):
            logger.debug("Rejected invalid scalar type for field '%s'", spec.name)
            return None

        if spec.value_type == "integer":
            try:
                num_val = int(raw_value)
            except (TypeError, ValueError):
                return None
            span = self._ground_number(raw_text, float(num_val), is_int=True)
            norm_str = str(num_val)
        elif spec.value_type == "number":
            try:
                num_val_f = float(raw_value)
            except (TypeError, ValueError):
                return None
            span = self._ground_number(raw_text, num_val_f, is_int=False)
            norm_str = f"{num_val_f:.2f}" if not num_val_f.is_integer() or spec.name not in {"cgpa", "percentage"} else str(num_val_f)
            if spec.name in {"subtotal", "tax_amount", "discount", "total_amount", "opening_balance", "closing_balance", "total_credits", "total_debits", "contract_value"}:
                norm_str = f"{num_val_f:.2f}"
        elif spec.value_type == "date":
            if not isinstance(raw_value, str) or not raw_value.strip():
                return None
            parsed_dt, span, ctx_ok = self._ground_date(raw_text, spec.name, raw_value)
            if parsed_dt is None:
                return None
            norm_str = parsed_dt.isoformat()
            if not ctx_ok:
                span = None
        else:
            if not isinstance(raw_value, str):
                return None
            norm_str = self._normalize_whitespace(raw_value)
            if not norm_str:
                return None
            span = self._ground_scalar_string(raw_text, norm_str)

        if spec.is_sensitive:
            masked_val = mask_sensitive_identifier(norm_str)
            grounded = span is not None
            if not grounded and self._reject_ungrounded:
                return None
            return ExtractionResult(
                field_name=spec.name,
                extracted_value=masked_val,
                original_value=masked_val if grounded else None,
                confidence_score=0.85 if grounded else 0.35,
                is_validated=grounded,
                validation_message=(
                    "AI-extracted sensitive identifier grounded and masked."
                    if grounded
                    else "AI-extracted sensitive identifier could not be grounded; flagged for review."
                ),
                needs_review=not grounded,
                field_type="scalar",
                structured_value=None,
                source_page=locate_source_page(raw_text, span[0]) if span else None,
                source_snippet=masked_val if grounded else None,
                extraction_method=self.extraction_method,
                is_sensitive=True,
            )

        grounded = span is not None
        if not grounded and self._reject_ungrounded:
            return None

        snippet = make_snippet(raw_text, span[0], span[1]) if span else None
        page = locate_source_page(raw_text, span[0]) if span else None

        return ExtractionResult(
            field_name=spec.name,
            extracted_value=norm_str,
            original_value=raw_text[span[0] : span[1]].strip() if span else None,
            confidence_score=0.85 if grounded else 0.35,
            is_validated=grounded,
            validation_message=(
                "AI-extracted value grounded in source document text."
                if grounded
                else "AI-extracted value could not be grounded in source text; flagged for human review."
            ),
            needs_review=not grounded,
            field_type="scalar",
            structured_value=None,
            source_page=page,
            source_snippet=snippet,
            extraction_method=self.extraction_method,
            is_sensitive=False,
        )

    def _validate_and_ground_list(
        self,
        raw_text: str,
        spec: FieldSchemaSpec,
        raw_value: Any,
    ) -> Optional[ExtractionResult]:
        if not isinstance(raw_value, list):
            return None
        cleaned_items = [
            self._normalize_whitespace(str(item))
            for item in raw_value
            if isinstance(item, (str, int, float)) and str(item).strip()
        ]
        if not cleaned_items:
            return None

        grounded_items: List[str] = []
        first_span: Optional[Tuple[int, int]] = None
        for item in cleaned_items:
            span = self._ground_scalar_string(raw_text, item)
            if span is not None:
                grounded_items.append(item)
                if first_span is None:
                    first_span = span

        if self._reject_ungrounded and not grounded_items:
            return None

        final_items = grounded_items if self._reject_ungrounded else cleaned_items
        all_grounded = len(grounded_items) == len(cleaned_items)
        snippet = make_snippet(raw_text, first_span[0], first_span[1]) if first_span else None
        page = locate_source_page(raw_text, first_span[0]) if first_span else None

        return ExtractionResult(
            field_name=spec.name,
            extracted_value=", ".join(final_items),
            original_value=", ".join(final_items) if all_grounded else None,
            confidence_score=0.84 if all_grounded else 0.40,
            is_validated=all_grounded,
            validation_message=(
                f"All {len(final_items)} list item(s) grounded in source document."
                if all_grounded
                else f"{len(grounded_items)} of {len(cleaned_items)} list item(s) grounded; flagged for human review."
            ),
            needs_review=not all_grounded,
            field_type="list",
            structured_value=final_items,
            source_page=page,
            source_snippet=snippet,
            extraction_method=self.extraction_method,
            is_sensitive=spec.is_sensitive,
        )

    def _ground_table_row(self, raw_text: str, row: Dict[str, Any]) -> Optional[Tuple[int, int]]:
        """Checks whether a nested table row's primary values co-occur in a nearby text window."""
        row_tokens: List[Tuple[str, Any]] = [
            (k, v) for k, v in row.items()
            if v is not None and not isinstance(v, (list, dict, bool)) and str(v).strip()
        ]
        if not row_tokens:
            return None

        spans: List[Tuple[int, int]] = []
        for _, val in row_tokens:
            if isinstance(val, (int, float)):
                sp = self._ground_number(raw_text, float(val), is_int=isinstance(val, int))
            else:
                sp = self._ground_scalar_string(raw_text, str(val))
                if sp is None:
                    try:
                        sp = self._ground_number(raw_text, float(val))
                    except ValueError:
                        sp = None
            if sp is None:
                return None
            spans.append(sp)

        min_start = min(s for s, _ in spans)
        max_end = max(e for _, e in spans)
        # Ensure row fields come from the same local region/line (<= 240 chars span)
        if (max_end - min_start) <= 240:
            return min_start, max_end
        return None

    def _validate_and_ground_table(
        self,
        raw_text: str,
        spec: FieldSchemaSpec,
        raw_value: Any,
    ) -> Optional[ExtractionResult]:
        if not isinstance(raw_value, list):
            return None

        allowed_cols = set(spec.item_schema.keys()) if spec.item_schema else None
        cleaned_rows: List[Dict[str, Any]] = []
        for entry in raw_value:
            if not isinstance(entry, dict) or not entry:
                return None
            if allowed_cols is not None:
                filtered = {k: v for k, v in entry.items() if k in allowed_cols}
            else:
                filtered = dict(entry)
            if not filtered:
                return None
            cleaned_rows.append(filtered)

        if not cleaned_rows:
            return None

        grounded_rows: List[Dict[str, Any]] = []
        first_span: Optional[Tuple[int, int]] = None
        for row in cleaned_rows:
            row_span = self._ground_table_row(raw_text, row)
            if row_span is not None:
                grounded_rows.append(row)
                if first_span is None:
                    first_span = row_span

        if self._reject_ungrounded and not grounded_rows:
            return None

        final_rows = grounded_rows if self._reject_ungrounded else cleaned_rows
        all_grounded = len(grounded_rows) == len(cleaned_rows)
        snippet = make_snippet(raw_text, first_span[0], first_span[1]) if first_span else None
        page = locate_source_page(raw_text, first_span[0]) if first_span else None

        return ExtractionResult(
            field_name=spec.name,
            extracted_value=f"{len(final_rows)} record(s)",
            original_value=snippet,
            confidence_score=0.84 if all_grounded else 0.40,
            is_validated=all_grounded,
            validation_message=(
                f"All {len(final_rows)} structured table row(s) grounded in source document."
                if all_grounded
                else f"{len(grounded_rows)} of {len(cleaned_rows)} table row(s) grounded; flagged for human review."
            ),
            needs_review=not all_grounded,
            field_type="table",
            structured_value=final_rows,
            source_page=page,
            source_snippet=snippet,
            extraction_method=self.extraction_method,
            is_sensitive=spec.is_sensitive,
        )

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
        *,
        category: Optional[str] = None,
        layout_context: Optional[Dict[str, Any]] = None,
    ) -> List[ExtractionResult]:
        """
        Executes AI extraction for the document category, validates output against
        CategorySchemaSpec, verifies source-text grounding, and returns ExtractionResult list.
        Raises AIProviderError cleanly if the provider is unavailable or fails.
        """
        if not raw_text or not raw_text.strip():
            return []

        active_category = (category or self.category or "unknown").strip().lower()
        schema: CategorySchemaSpec = get_extraction_schema(active_category)

        if not self._provider.is_available():
            raise AIProviderError(
                f"AI provider '{self._provider.provider_name}' is unavailable or disabled.",
                provider_name=self._provider.provider_name,
                error_code="AI_PROVIDER_UNAVAILABLE",
            )

        request = AIExtractionRequest(
            category=schema.category,
            source_text=raw_text,
            schema_spec=schema.to_prompt_schema(),
            layout_context=layout_context,
        )

        response = self._provider.extract_structured(request)
        if not isinstance(response.data, dict):
            raise AIProviderError(
                "AI extraction response data must be a dictionary.",
                provider_name=self._provider.provider_name,
                error_code="AI_MALFORMED_RESPONSE",
            )

        if not response.data:
            return []

        payload_fields = response.data
        if (
            "fields" not in schema.fields
            and isinstance(response.data.get("fields"), dict)
            and set(response.data.keys()) <= {"category", "description", "fields", "data"}
        ):
            payload_fields = response.data["fields"]

        results: List[ExtractionResult] = []
        for field_name, raw_val in payload_fields.items():
            # Reject unexpected field names not defined in canonical category schema
            spec = schema.fields.get(field_name)
            if spec is None:
                logger.debug(
                    "Ignored unexpected AI field '%s' not in schema '%s'",
                    field_name,
                    schema.category,
                )
                continue

            if spec.field_type == "scalar":
                res = self._validate_and_ground_scalar(raw_text, spec, raw_val)
            elif spec.field_type == "list":
                res = self._validate_and_ground_list(raw_text, spec, raw_val)
            elif spec.field_type == "table":
                res = self._validate_and_ground_table(raw_text, spec, raw_val)
            else:
                res = None

            if res is not None:
                results.append(res)

        return results
