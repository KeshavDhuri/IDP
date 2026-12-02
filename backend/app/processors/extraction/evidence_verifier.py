"""
Centralized Evidence Verification and Confidence Scoring System (Phase 13.6).

Verifies extracted field candidates against both original document text and Phase 13.4
layout representations (`LayoutDocument`, `LayoutPage`, `LayoutBlock`, `LayoutLine`,
`LayoutWord`, `LayoutTable`), computes calibrated confidence scores within `[0.0, 1.0]`,
enforces conservative source-page provenance without guessing, and reconciles deterministic
vs AI candidates cleanly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.config import get_settings
from app.processors.extraction.base import (
    extract_enclosing_line,
    is_instruction_payload_value,
    is_instruction_tainted_text,
    locate_source_page,
    make_snippet,
    mask_sensitive_identifier,
    parse_amount,
    parse_date_iso,
)
from app.processors.extraction.schemas_registry import FieldSchemaSpec
from app.processors.field_extractors.base import ExtractionResult
from app.processors.layout_extractor import LayoutDocument, LayoutPage

settings = get_settings()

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

NUMBER_CONTEXT_HINTS: Dict[str, Tuple[str, ...]] = {
    "subtotal": ("subtotal", "sub-total", "sub total"),
    "tax_amount": ("tax", "vat", "gst", "hst"),
    "discount": ("discount", "rebate", "promo"),
    "total_amount": ("total", "grand total", "amount due", "balance due"),
    "opening_balance": ("opening", "beginning", "previous balance"),
    "closing_balance": ("closing", "ending", "new balance", "final balance"),
    "total_credits": ("credit", "deposit"),
    "total_debits": ("debit", "withdrawal"),
    "cgpa": ("cgpa", "gpa"),
    "percentage": ("percent", "%", "score", "marks"),
}

NUMBER_CONFLICT_HINTS: Dict[str, Tuple[str, ...]] = {
    "subtotal": ("grand total", "total due", "tax", "discount"),
    "tax_amount": ("subtotal", "grand total", "discount"),
    "discount": ("subtotal", "tax", "grand total"),
    "total_amount": ("subtotal", "discount", "tax"),
    "opening_balance": ("closing balance", "ending balance", "total credits", "total debits"),
    "closing_balance": ("opening balance", "beginning balance", "total credits", "total debits"),
}

DATE_CANDIDATE_RE = re.compile(
    r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|"
    r"[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4})\b"
)


def clamp_confidence(score: Optional[float], default: float = 0.5) -> float:
    """Clamps a confidence value strictly into [0.0, 1.0]."""
    if score is None:
        return round(min(max(default, 0.0), 1.0), 4)
    return round(min(max(float(score), 0.0), 1.0), 4)


@dataclass(frozen=True)
class EvidenceCheckResult:
    """Result of grounding verification across raw_text and optional LayoutDocument."""
    is_grounded: bool
    evidence_strength: float
    source_page: Optional[int]
    source_snippet: Optional[str]
    matched_text: Optional[str]
    match_source: str  # "layout_table" | "layout_line" | "layout_word" | "raw_text" | "none"
    partial_grounding: bool = False
    injection_tainted: bool = False


class EvidenceVerifier:
    """
    Verifies field evidence conservatively against raw text and normalized layout geometry.
    Avoids permissive fuzzy matching and never fabricates page numbers.
    """

    @staticmethod
    def _normalize_ws(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()

    @staticmethod
    def _span_is_tainted(text: str, span: Tuple[int, int]) -> bool:
        return is_instruction_tainted_text(extract_enclosing_line(text, span[0], span[1]))

    @classmethod
    def _find_scalar_span_checked(
        cls,
        text: str,
        needle_raw: str,
    ) -> Tuple[Optional[Tuple[int, int]], bool]:
        needle = re.sub(r"\s+", " ", needle_raw or "").strip()
        if not needle or not text:
            return None, False

        parts = [re.escape(part) for part in needle.split(" ")]
        pattern = r"\s+".join(parts)
        if len(needle) <= 8 and needle.isalnum():
            pattern = rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z0-9])"

        saw_tainted = False
        for m in re.finditer(pattern, text, re.IGNORECASE):
            span = (m.start(), m.end())
            if cls._span_is_tainted(text, span):
                saw_tainted = True
                continue
            return span, False
        return None, saw_tainted

    @classmethod
    def _find_scalar_span(cls, text: str, needle_raw: str) -> Optional[Tuple[int, int]]:
        span, _ = cls._find_scalar_span_checked(text, needle_raw)
        return span

    @classmethod
    def _find_number_span(cls, text: str, value: float, is_int: bool = False) -> Optional[Tuple[int, int]]:
        if not text:
            return None
        if is_int:
            num_str = str(int(value))
            for m in re.finditer(rf"(?<!\d){re.escape(num_str)}(?!\d)", text):
                span = (m.start(), m.end())
                if not cls._span_is_tainted(text, span):
                    return span
            return None

        candidates: List[str] = []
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
            candidates.extend([f"{int(int_p):,}.{frac_p}", dec_2, dec_raw])

        for cand in candidates:
            for m in re.finditer(rf"(?<![\d.]){re.escape(cand)}(?![\d.])", text):
                span = (m.start(), m.end())
                if not cls._span_is_tainted(text, span):
                    return span
        return None

    @classmethod
    def _find_number_span_for_field_checked(
        cls,
        text: str,
        field_name: str,
        value: float,
        is_int: bool = False,
    ) -> Tuple[Optional[Tuple[int, int]], bool, bool]:
        """
        Finds numeric span in `text` excluding instruction-tainted lines and verifies
        surrounding label context when competing financial labels are present.
        Returns `(span, context_ok, saw_tainted)`.
        """
        if not text:
            return None, False, False

        if is_int:
            cand_patterns = [rf"(?<!\d){re.escape(str(int(value)))}(?!\d)"]
        else:
            candidates: List[str] = []
            if float(value).is_integer():
                int_part = int(value)
                candidates.extend([
                    f"{int_part:,}.00", f"{int_part}.00",
                    f"{int_part:,}.0", f"{int_part}.0",
                    f"{int_part:,}", f"{int_part}",
                ])
            else:
                dec_2 = f"{value:.2f}"
                dec_raw = f"{value:g}"
                int_p, frac_p = dec_2.split(".")
                candidates.extend([f"{int(int_p):,}.{frac_p}", dec_2, dec_raw])
            cand_patterns = [rf"(?<![\d.]){re.escape(c)}(?![\d.])" for c in candidates]

        spans: List[Tuple[int, int]] = []
        seen_starts = set()
        saw_tainted = False
        for pat in cand_patterns:
            for m in re.finditer(pat, text):
                if m.start() not in seen_starts:
                    seen_starts.add(m.start())
                    sp = (m.start(), m.end())
                    if cls._span_is_tainted(text, sp):
                        saw_tainted = True
                        continue
                    spans.append(sp)
        if not spans:
            return None, False, saw_tainted

        expected_hints = NUMBER_CONTEXT_HINTS.get(field_name)
        conflict_hints = NUMBER_CONFLICT_HINTS.get(field_name)
        if not expected_hints:
            return spans[0], True, False

        for start, end in spans:
            line_start = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", end)
            if line_end == -1:
                line_end = len(text)
            window = text[max(line_start, start - 60) : min(line_end, end + 20)].lower()
            if any(h in window for h in expected_hints):
                return (start, end), True, False

        # Fallback: pick first occurrence NOT contradicted by a competing financial label
        for start, end in spans:
            line_start = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", end)
            if line_end == -1:
                line_end = len(text)
            window = text[max(line_start, start - 60) : min(line_end, end + 20)].lower()
            if conflict_hints and any(ch in window for ch in conflict_hints):
                continue
            return (start, end), True, False

        return None, False, saw_tainted

    @classmethod
    def _find_number_span_for_field(
        cls,
        text: str,
        field_name: str,
        value: float,
        is_int: bool = False,
    ) -> Tuple[Optional[Tuple[int, int]], bool]:
        span, ctx_ok, _ = cls._find_number_span_for_field_checked(text, field_name, value, is_int=is_int)
        return span, ctx_ok

    @classmethod
    def _find_date_span(
        cls,
        text: str,
        field_name: str,
        raw_val: str,
    ) -> Tuple[Optional[date], Optional[Tuple[int, int]], bool]:
        target_dt = parse_date_iso(raw_val)
        if target_dt is None or not text:
            return target_dt, None, False

        all_spans = [
            m for m in DATE_CANDIDATE_RE.finditer(text)
            if not cls._span_is_tainted(text, (m.start(), m.end()))
        ]
        matching_spans: List[Tuple[int, int]] = []
        for m in all_spans:
            if parse_date_iso(m.group(0)) == target_dt:
                matching_spans.append((m.start(), m.end()))

        if not matching_spans:
            return target_dt, None, False

        hints = DATE_CONTEXT_HINTS.get(field_name)
        if not hints or len(all_spans) == 1:
            return target_dt, matching_spans[0], True

        for start, end in matching_spans:
            window = text[max(0, start - 90) : min(len(text), end + 30)].lower()
            if any(h in window for h in hints):
                return target_dt, (start, end), True

        return target_dt, None, False

    @staticmethod
    def _page_text(page: LayoutPage) -> str:
        """Assembles layout page text deterministically from blocks and lines."""
        if not page.blocks:
            return ""
        return "\n".join(b.text for b in page.blocks if b.text and b.text.strip())

    def _locate_in_layout_checked(
        self,
        layout_doc: Optional[LayoutDocument],
        *,
        value_type: str,
        field_name: str,
        val_str: str,
        num_val: Optional[float] = None,
        is_int: bool = False,
    ) -> Tuple[Optional[Tuple[int, str, str, float]], bool]:
        """
        Searches `LayoutPage` blocks/lines/words and `LayoutTable` rows for untainted
        grounded evidence and returns `((page_number, snippet, matched_text, strength), saw_tainted)`.
        Never accepts instruction-tainted lines or guesses a page number.
        """
        if not layout_doc or not layout_doc.pages:
            return None, False

        saw_tainted = False
        for page in layout_doc.pages:
            for block in page.blocks:
                for line in block.lines:
                    line_txt = line.text or ""
                    span: Optional[Tuple[int, int]] = None
                    if value_type in {"number", "integer"} and num_val is not None:
                        n_span, n_ctx_ok = self._find_number_span_for_field(
                            line_txt, field_name, num_val, is_int=is_int
                        )
                        span = n_span if n_ctx_ok else None
                    elif value_type == "date":
                        _, d_span, ctx_ok = self._find_date_span(line_txt, field_name, val_str)
                        span = d_span if ctx_ok else None
                    else:
                        span = self._find_scalar_span(line_txt, val_str)

                    if span is not None:
                        if is_instruction_tainted_text(line_txt):
                            saw_tainted = True
                            continue
                        matched = line_txt[span[0] : span[1]].strip()
                        snippet = self._normalize_ws(line_txt)[:180]
                        return (page.page_number, snippet, matched, 0.92), False
                    elif value_type not in {"number", "integer", "date"} and is_instruction_tainted_text(line_txt):
                        # Track whether the candidate only appeared inside an instruction-tainted layout line
                        _, line_tainted = self._find_scalar_span_checked(line_txt, val_str)
                        if line_tainted:
                            saw_tainted = True

                # Check block text when value spans across wrapped lines in a block
                blk_txt = block.text or ""
                if value_type not in {"number", "integer", "date"}:
                    b_span, blk_tainted = self._find_scalar_span_checked(blk_txt, val_str)
                    if blk_tainted:
                        saw_tainted = True
                    if b_span is not None:
                        matched = blk_txt[b_span[0] : b_span[1]].strip()
                        snippet = make_snippet(blk_txt, b_span[0], b_span[1])
                        return (page.page_number, snippet, matched, 0.89), False

        return None, saw_tainted

    def _locate_in_layout(
        self,
        layout_doc: Optional[LayoutDocument],
        *,
        value_type: str,
        field_name: str,
        val_str: str,
        num_val: Optional[float] = None,
        is_int: bool = False,
    ) -> Optional[Tuple[int, str, str, float]]:
        hit, _ = self._locate_in_layout_checked(
            layout_doc,
            value_type=value_type,
            field_name=field_name,
            val_str=val_str,
            num_val=num_val,
            is_int=is_int,
        )
        return hit

    def _verify_table_row_in_layout_or_text(
        self,
        raw_text: str,
        layout_doc: Optional[LayoutDocument],
        row: Dict[str, Any],
    ) -> Tuple[bool, Optional[int], Optional[str], str]:
        row_tokens = [
            (k, v) for k, v in row.items()
            if v is not None and not isinstance(v, (list, dict, bool)) and str(v).strip()
        ]
        if not row_tokens:
            return False, None, None, "none"

        # 1. Check detected LayoutTables or same-line co-occurrence inside LayoutPages
        if layout_doc and layout_doc.pages:
            for page in layout_doc.pages:
                for tbl in page.tables:
                    for t_row in tbl.rows:
                        row_line = " ".join(c.text for c in t_row.cells)
                        if is_instruction_tainted_text(row_line):
                            continue
                        if self._all_tokens_present(row_line, row_tokens):
                            return True, page.page_number, row_line[:180], "layout_table"
                for block in page.blocks:
                    for line in block.lines:
                        line_txt = line.text or ""
                        if is_instruction_tainted_text(line_txt):
                            continue
                        if self._all_tokens_present(line_txt, row_tokens):
                            return True, page.page_number, line_txt[:180], "layout_line"

        # 2. Check raw_text sliding local span (<= 240 chars)
        spans: List[Tuple[int, int]] = []
        for _, val in row_tokens:
            if isinstance(val, (int, float)):
                sp = self._find_number_span(raw_text, float(val), is_int=isinstance(val, int))
            else:
                sp = self._find_scalar_span(raw_text, str(val))
                if sp is None:
                    try:
                        sp = self._find_number_span(raw_text, float(val))
                    except ValueError:
                        sp = None
            if sp is None:
                return False, None, None, "none"
            spans.append(sp)

        min_s = min(s for s, _ in spans)
        max_e = max(e for _, e in spans)
        if (max_e - min_s) <= 240:
            return True, locate_source_page(raw_text, min_s), make_snippet(raw_text, min_s, max_e), "raw_text"
        return False, None, None, "none"

    def _all_tokens_present(self, text: str, row_tokens: Sequence[Tuple[str, Any]]) -> bool:
        for _, val in row_tokens:
            if isinstance(val, (int, float)):
                sp = self._find_number_span(text, float(val), is_int=isinstance(val, int))
            else:
                sp = self._find_scalar_span(text, str(val))
                if sp is None:
                    try:
                        sp = self._find_number_span(text, float(val))
                    except ValueError:
                        sp = None
            if sp is None:
                return False
        return True

    def verify_extraction_result(
        self,
        res: ExtractionResult,
        raw_text: str,
        *,
        spec: Optional[FieldSchemaSpec] = None,
        layout_doc: Optional[LayoutDocument] = None,
    ) -> EvidenceCheckResult:
        """
        Verifies a single ExtractionResult candidate against raw_text and optional
        LayoutDocument without guessing page numbers or allowing weak fuzzy matches.
        """
        is_sensitive = bool(res.is_sensitive or (spec.is_sensitive if spec else False))
        field_type = res.field_type or (spec.field_type if spec else "scalar")
        value_type = spec.value_type if spec else "string"

        # 1. List fields
        if field_type == "list" and isinstance(res.structured_value, list):
            items = [self._normalize_ws(str(x)) for x in res.structured_value if str(x).strip()]
            if not items:
                return EvidenceCheckResult(False, 0.0, None, None, None, "none")

            matched_pages: List[int] = []
            first_snippet: Optional[str] = None
            best_source = "none"
            grounded_count = 0

            for item in items:
                hit = self._locate_in_layout(
                    layout_doc,
                    value_type="string",
                    field_name=res.field_name,
                    val_str=item,
                )
                if hit is not None:
                    grounded_count += 1
                    pg, snip, _, src = hit
                    matched_pages.append(pg)
                    if first_snippet is None:
                        first_snippet = snip
                        best_source = src
                    continue

                span = self._find_scalar_span(raw_text, item)
                if span is not None:
                    grounded_count += 1
                    pg = locate_source_page(raw_text, span[0])
                    if pg is not None:
                        matched_pages.append(pg)
                    if first_snippet is None:
                        first_snippet = make_snippet(raw_text, span[0], span[1])
                        best_source = "raw_text"

            if grounded_count == 0:
                return EvidenceCheckResult(False, 0.0, None, None, None, "none")

            all_ok = grounded_count == len(items)
            ratio = grounded_count / len(items)
            strength = (0.90 if best_source != "raw_text" else 0.85) if all_ok else round(0.40 + 0.30 * ratio, 4)
            chosen_page = matched_pages[0] if matched_pages else None
            return EvidenceCheckResult(
                is_grounded=all_ok,
                evidence_strength=strength,
                source_page=chosen_page,
                source_snippet=first_snippet,
                matched_text=", ".join(items[:3]),
                match_source=best_source,
                partial_grounding=not all_ok,
            )

        # 2. Table fields
        if field_type == "table" and isinstance(res.structured_value, list):
            rows = [r for r in res.structured_value if isinstance(r, dict)]
            if not rows:
                return EvidenceCheckResult(False, 0.0, None, None, None, "none")

            grounded_rows = 0
            first_page: Optional[int] = None
            first_snippet = None
            best_source = "none"

            for row in rows:
                ok, pg, snip, src = self._verify_table_row_in_layout_or_text(raw_text, layout_doc, row)
                if ok:
                    grounded_rows += 1
                    if first_page is None and pg is not None:
                        first_page = pg
                    if first_snippet is None:
                        first_snippet = snip
                        best_source = src

            if grounded_rows == 0:
                return EvidenceCheckResult(False, 0.0, None, None, None, "none")

            all_ok = grounded_rows == len(rows)
            ratio = grounded_rows / len(rows)
            strength = (0.92 if best_source.startswith("layout") else 0.85) if all_ok else round(0.45 + 0.25 * ratio, 4)
            return EvidenceCheckResult(
                is_grounded=all_ok,
                evidence_strength=strength,
                source_page=first_page,
                source_snippet=first_snippet,
                matched_text=f"{grounded_rows}/{len(rows)} rows",
                match_source=best_source,
                partial_grounding=not all_ok,
            )

        # 3. Scalar fields
        val_str = self._normalize_ws(res.extracted_value or "")
        if not val_str:
            return EvidenceCheckResult(False, 0.0, None, None, None, "none")

        if is_instruction_payload_value(val_str):
            return EvidenceCheckResult(False, 0.0, None, None, None, "none", False, True)

        # Sensitive masked values may already be masked (e.g., '****1234'): match trailing visible chars
        if is_sensitive and val_str.startswith("*"):
            tail = val_str.lstrip("*")
            if len(tail) >= 3:
                hit_l, _ = self._locate_in_layout_checked(
                    layout_doc, value_type="string", field_name=res.field_name, val_str=tail
                )
                if hit_l is not None:
                    pg, _, _, _ = hit_l
                    return EvidenceCheckResult(True, 0.90, pg, val_str, val_str, "layout_line")
                span, _ = self._find_scalar_span_checked(raw_text, tail)
                if span is not None:
                    return EvidenceCheckResult(
                        True, 0.86, locate_source_page(raw_text, span[0]), val_str, val_str, "raw_text"
                    )
            return EvidenceCheckResult(False, 0.0, None, None, None, "none")

        # Numeric check
        num_val: Optional[float] = None
        is_int = value_type == "integer"
        if value_type in {"number", "integer"} or (
            res.field_name in {"subtotal", "tax_amount", "discount", "total_amount", "opening_balance", "closing_balance", "total_credits", "total_debits", "contract_value", "cgpa", "percentage", "graduation_year"}
        ):
            num_val = parse_amount(val_str)

        if value_type == "date" or (
            res.field_name in {"invoice_date", "due_date", "transaction_date", "date_of_birth", "issue_date", "expiry_date", "effective_date", "execution_date"}
        ):
            hit_l, _ = self._locate_in_layout_checked(
                layout_doc, value_type="date", field_name=res.field_name, val_str=val_str
            )
            if hit_l is not None:
                pg, snip, matched, strength = hit_l
                return EvidenceCheckResult(True, strength, pg, snip, matched, "layout_line")

            _, span, ctx_ok = self._find_date_span(raw_text, res.field_name, val_str)
            if ctx_ok and span is not None:
                return EvidenceCheckResult(
                    True,
                    0.86,
                    locate_source_page(raw_text, span[0]),
                    make_snippet(raw_text, span[0], span[1]),
                    raw_text[span[0] : span[1]].strip(),
                    "raw_text",
                )
            return EvidenceCheckResult(False, 0.0, None, None, None, "none")

        if num_val is not None and value_type in {"number", "integer"}:
            hit_l, saw_layout_taint = self._locate_in_layout_checked(
                layout_doc, value_type=value_type, field_name=res.field_name,
                val_str=val_str, num_val=num_val, is_int=is_int,
            )
            if hit_l is not None:
                pg, snip, matched, strength = hit_l
                return EvidenceCheckResult(True, strength, pg, snip, matched, "layout_line")

            span, n_ctx_ok, saw_raw_taint = self._find_number_span_for_field_checked(
                raw_text, res.field_name, num_val, is_int=is_int
            )
            if n_ctx_ok and span is not None:
                return EvidenceCheckResult(
                    True,
                    0.86,
                    locate_source_page(raw_text, span[0]),
                    make_snippet(raw_text, span[0], span[1]),
                    raw_text[span[0] : span[1]].strip(),
                    "raw_text",
                )
            return EvidenceCheckResult(
                False, 0.0, None, None, None, "none", False, bool(saw_layout_taint or saw_raw_taint)
            )

        # String scalar (with optional original_value fallback)
        saw_tainted = False
        for probe in [val_str, self._normalize_ws(res.original_value or "")]:
            if not probe:
                continue
            hit_l, hit_taint = self._locate_in_layout_checked(
                layout_doc, value_type="string", field_name=res.field_name, val_str=probe
            )
            saw_tainted = saw_tainted or hit_taint
            if hit_l is not None:
                pg, snip, matched, strength = hit_l
                if is_sensitive:
                    snip = mask_sensitive_identifier(val_str)
                    matched = snip
                return EvidenceCheckResult(True, strength, pg, snip, matched, "layout_line")

            span, raw_taint = self._find_scalar_span_checked(raw_text, probe)
            saw_tainted = saw_tainted or raw_taint
            if span is not None:
                snip = mask_sensitive_identifier(val_str) if is_sensitive else make_snippet(raw_text, span[0], span[1])
                matched = snip if is_sensitive else raw_text[span[0] : span[1]].strip()
                return EvidenceCheckResult(
                    True,
                    0.85,
                    locate_source_page(raw_text, span[0]),
                    snip,
                    matched,
                    "raw_text",
                )

        return EvidenceCheckResult(False, 0.0, None, None, None, "none", False, saw_tainted)

    @staticmethod
    def canonical_comparable(res: ExtractionResult, value_type: str = "string") -> Any:
        """Normalizes a candidate value for fair deterministic vs AI agreement comparison."""
        if res.field_type in {"list", "table"} and isinstance(res.structured_value, list):
            if res.field_type == "list":
                return [re.sub(r"\s+", " ", str(x)).strip().lower() for x in res.structured_value]
            return res.structured_value

        text = re.sub(r"\s+", " ", res.extracted_value or "").strip()
        if value_type in {"number", "integer"}:
            amt = parse_amount(text)
            return round(amt, 2) if amt is not None else text.lower()
        if value_type == "date":
            dt = parse_date_iso(text)
            return dt.isoformat() if dt else text.lower()
        return text.lower()

    def values_agree(
        self,
        det_res: ExtractionResult,
        ai_res: ExtractionResult,
        *,
        value_type: str = "string",
    ) -> bool:
        """Determines whether deterministic and AI results agree semantically."""
        c1 = self.canonical_comparable(det_res, value_type)
        c2 = self.canonical_comparable(ai_res, value_type)
        if isinstance(c1, float) and isinstance(c2, float):
            return abs(c1 - c2) <= 0.02
        return c1 == c2

    def enrich_single_result(
        self,
        res: ExtractionResult,
        raw_text: str,
        *,
        spec: Optional[FieldSchemaSpec] = None,
        layout_doc: Optional[LayoutDocument] = None,
        source_kind: str = "rule",
        threshold: Optional[float] = None,
    ) -> ExtractionResult:
        """
        Verifies provenance and calibrates confidence for a single deterministic or AI candidate.
        """
        thresh = threshold if threshold is not None else settings.DEFAULT_CONFIDENCE_THRESHOLD
        ev = self.verify_extraction_result(res, raw_text, spec=spec, layout_doc=layout_doc)

        if ev.source_page is not None and res.source_page is None:
            res.source_page = ev.source_page
        elif ev.source_page is not None and layout_doc is not None:
            # Prefer verified layout page number over absent markers
            res.source_page = ev.source_page

        if ev.source_snippet and not res.source_snippet:
            res.source_snippet = ev.source_snippet

        if ev.injection_tainted:
            res.confidence_score = clamp_confidence(0.15)
            res.is_validated = False
            res.needs_review = True
            res.source_page = None
            res.source_snippet = None
            res.original_value = None
            res.validation_message = (
                "Candidate matched only prompt-injection or instruction-override text; "
                "rejected as untrusted evidence and flagged for human review."
            )
            return res

        if source_kind == "ai":
            if ev.is_grounded:
                base_conf = min(0.92, max(0.82, ev.evidence_strength))
                res.confidence_score = clamp_confidence(base_conf)
                # AI extraction requires validation + threshold check (and sensitive confirmation below)
                res.is_validated = res.is_validated and not ev.partial_grounding
            elif ev.partial_grounding:
                res.confidence_score = clamp_confidence(min(0.62, thresh - 0.08))
                res.is_validated = False
                res.needs_review = True
            else:
                res.confidence_score = clamp_confidence(0.35)
                res.is_validated = False
                res.needs_review = True
                res.source_page = None
                res.source_snippet = None
        else:
            # Preserve deterministic confidence if grounded, slightly adjust if layout strengthens
            if ev.is_grounded and res.is_validated:
                res.confidence_score = clamp_confidence(max(res.confidence_score, min(0.95, ev.evidence_strength)))
            else:
                res.confidence_score = clamp_confidence(res.confidence_score)

        if res.confidence_score < thresh or not res.is_validated:
            res.needs_review = True
        return res

    def reconcile_pair(
        self,
        det_res: ExtractionResult,
        ai_res: ExtractionResult,
        raw_text: str,
        *,
        spec: Optional[FieldSchemaSpec] = None,
        layout_doc: Optional[LayoutDocument] = None,
        threshold: Optional[float] = None,
    ) -> ExtractionResult:
        """
        Reconciles deterministic and AI candidates for the same field using evidence strength
        and confidence calibration. Never guesses blindly or picks arbitrary order.
        """
        thresh = threshold if threshold is not None else settings.DEFAULT_CONFIDENCE_THRESHOLD
        value_type = spec.value_type if spec else "string"
        is_sensitive = bool(det_res.is_sensitive or ai_res.is_sensitive or (spec and spec.is_sensitive))

        det_ev = self.verify_extraction_result(det_res, raw_text, spec=spec, layout_doc=layout_doc)
        ai_ev = self.verify_extraction_result(ai_res, raw_text, spec=spec, layout_doc=layout_doc)

        # Case 1: Deterministic and AI agree
        if self.values_agree(det_res, ai_res, value_type=value_type):
            strongest_ev = det_ev if det_ev.evidence_strength >= ai_ev.evidence_strength else ai_ev
            winner = ExtractionResult(
                field_name=det_res.field_name,
                extracted_value=det_res.extracted_value,
                original_value=det_res.original_value or ai_res.original_value,
                confidence_score=det_res.confidence_score,
                is_validated=det_res.is_validated,
                validation_message=det_res.validation_message,
                needs_review=det_res.needs_review,
                field_type=det_res.field_type,
                structured_value=det_res.structured_value or ai_res.structured_value,
                source_page=strongest_ev.source_page or det_res.source_page or ai_res.source_page,
                source_snippet=det_res.source_snippet or strongest_ev.source_snippet or ai_res.source_snippet,
                extraction_method="hybrid_verified",
                is_sensitive=is_sensitive,
            )
            if det_ev.is_grounded or ai_ev.is_grounded:
                boosted = max(det_res.confidence_score, ai_res.confidence_score, strongest_ev.evidence_strength) + 0.05
                winner.confidence_score = clamp_confidence(min(0.97, boosted))
                base_msg = (det_res.validation_message or "Verified field").rstrip(".")
                winner.validation_message = f"{base_msg}; confirmed by rule-based and AI extraction agreement."
            else:
                winner.confidence_score = clamp_confidence(min(0.55, thresh - 0.15))
                winner.is_validated = False
                winner.needs_review = True
                winner.validation_message = (
                    "Rule-based and AI values agree, but supporting document evidence could not be verified."
                )

            if winner.confidence_score < thresh or not winner.is_validated:
                winner.needs_review = True
            return winner

        # Compatible string expansion (e.g., rule normalized 'B.Tech' from 'Bachelor of Technology' vs AI full title)
        if (
            value_type == "string"
            and det_ev.is_grounded
            and ai_ev.is_grounded
            and not is_sensitive
        ):
            det_orig = re.sub(r"\s+", " ", (det_res.original_value or "").strip()).lower()
            ai_val_norm = re.sub(r"\s+", " ", (ai_res.extracted_value or "").strip()).lower()
            det_val_norm = re.sub(r"\s+", " ", (det_res.extracted_value or "").strip()).lower()
            is_compatible_expansion = False
            chosen_text = det_res.extracted_value
            if det_orig and len(det_orig) >= 4 and re.search(rf"(?<!\w){re.escape(det_orig)}(?!\w)", ai_val_norm):
                is_compatible_expansion = True
                chosen_text = ai_res.extracted_value
            elif det_val_norm and len(det_val_norm) >= 4 and re.search(rf"(?<!\w){re.escape(det_val_norm)}(?!\w)", ai_val_norm):
                is_compatible_expansion = True
                chosen_text = ai_res.extracted_value
            if is_compatible_expansion:
                strongest_ev = ai_ev if ai_ev.evidence_strength >= det_ev.evidence_strength else det_ev
                return ExtractionResult(
                    field_name=det_res.field_name,
                    extracted_value=chosen_text,
                    original_value=ai_res.original_value or det_res.original_value,
                    confidence_score=clamp_confidence(min(0.95, max(det_res.confidence_score, ai_res.confidence_score) + 0.03)),
                    is_validated=True,
                    validation_message="Verified compatible expansion confirmed by rule-based and AI extraction.",
                    needs_review=False,
                    field_type=det_res.field_type,
                    structured_value=det_res.structured_value or ai_res.structured_value,
                    source_page=strongest_ev.source_page or det_res.source_page,
                    source_snippet=strongest_ev.source_snippet or det_res.source_snippet,
                    extraction_method="hybrid_verified",
                    is_sensitive=is_sensitive,
                )

        # Case 2: Conflict between deterministic and AI
        det_label = "[MASKED]" if is_sensitive else str(det_res.extracted_value or "")
        ai_label = "[MASKED]" if is_sensitive else str(ai_res.extracted_value or "")

        # Prefer grounded candidate over ungrounded hallucination, but still check conflict
        if det_ev.is_grounded and not ai_ev.is_grounded:
            chosen = ExtractionResult(**vars(det_res))
            chosen.source_page = det_ev.source_page or chosen.source_page
            chosen.source_snippet = chosen.source_snippet or det_ev.source_snippet
            chosen.confidence_score = clamp_confidence(min(det_res.confidence_score, 0.80))
            chosen.extraction_method = "hybrid_verified"
            chosen.validation_message = (
                f"{(det_res.validation_message or 'Verified').rstrip('.')}; ungrounded AI candidate ignored."
            )
            return chosen

        if ai_ev.is_grounded and not det_ev.is_grounded:
            chosen = ExtractionResult(**vars(ai_res))
            chosen.source_page = ai_ev.source_page
            chosen.source_snippet = ai_ev.source_snippet
            chosen.confidence_score = clamp_confidence(min(0.66, thresh - 0.04))
            chosen.is_validated = False
            chosen.needs_review = True
            chosen.extraction_method = "hybrid_conflict"
            chosen.validation_message = (
                f"Conflict resolved in favor of grounded AI evidence, review required "
                f"(Rule: '{det_label}' vs AI: '{ai_label}')."
            )
            return chosen

        # Both grounded with different values -> genuine ambiguity/conflict
        use_ai = ai_ev.evidence_strength > (det_ev.evidence_strength + 0.05)
        winner_src = ai_res if use_ai else det_res
        winner_ev = ai_ev if use_ai else det_ev
        chosen = ExtractionResult(**vars(winner_src))
        chosen.source_page = winner_ev.source_page or chosen.source_page
        chosen.source_snippet = chosen.source_snippet or winner_ev.source_snippet
        chosen.confidence_score = clamp_confidence(min(0.58, thresh - 0.12))
        chosen.is_validated = False
        chosen.needs_review = True
        chosen.extraction_method = "hybrid_conflict"
        chosen.validation_message = (
            f"Extraction conflict requires human review (Rule: '{det_label}' vs AI: '{ai_label}')."
        )
        return chosen


evidence_verifier = EvidenceVerifier()
