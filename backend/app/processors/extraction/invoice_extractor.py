"""
Invoice Specialized Extractor.
Extracts invoice metadata, vendor/customer details, financial totals,
ordered line items, and validates date and subtotal/tax/discount/total consistency.
"""
import re
from typing import Any, Dict, List, Optional

from app.processors.extraction.base import (
    BaseDocumentExtractor,
    build_result,
    detect_currency,
    extract_labeled_pattern,
    parse_amount,
    parse_date_iso,
)
from app.processors.field_extractors.base import ExtractionResult


class InvoiceExtractor(BaseDocumentExtractor):
    """Deterministic extractor and financial validator for Invoices."""

    category = "invoice"
    extraction_method = "rule_based_invoice"

    INVOICE_NO_RE = re.compile(
        r"\b(?:invoice\s*(?:number\b|no\.?\b|#)|inv\s*#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-_/]*\d[A-Z0-9\-_/]{0,34})",
        re.IGNORECASE,
    )
    INVOICE_DATE_RE = re.compile(
        r"invoice\s+date\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25}?)(?=\n|\s{2,}|$)",
        re.IGNORECASE,
    )
    DUE_DATE_RE = re.compile(
        r"due\s+date\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25}?)(?=\n|\s{2,}|$)",
        re.IGNORECASE,
    )
    PAYMENT_TERMS_RE = re.compile(
        r"payment\s+terms\s*[:\-]\s*([^\n]{2,60})",
        re.IGNORECASE,
    )
    VENDOR_NAME_RE = re.compile(
        r"(?:vendor|from|seller|supplier|billed\s+by)\s*[:\-]\s*([^\n]{2,80})",
        re.IGNORECASE,
    )
    VENDOR_TAX_RE = re.compile(
        r"(?:vendor\s+(?:tax\s*(?:id|no)|gstin|vat|tin)|seller\s+tax\s+id|gstin|vat\s*(?:id|no)|tax\s*id)\s*[:\-]\s*([A-Z0-9\-]{5,30})",
        re.IGNORECASE,
    )
    CUSTOMER_TAX_RE = re.compile(
        r"(?:customer\s+(?:tax\s*(?:id|no)|gstin|vat|tin)|buyer\s+tax\s+id)\s*[:\-]\s*([A-Z0-9\-]{5,30})",
        re.IGNORECASE,
    )
    SUBTOTAL_RE = re.compile(
        r"\bsub[-\s]?total\s*[:\-]\s*([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    TAX_AMOUNT_RE = re.compile(
        r"\b(?:sales\s+tax|tax(?:\s+amount)?(?:\s*\(\s*\d+(?:\.\d+)?%\s*\))?|vat|gst)\s*[:\-]\s*([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    DISCOUNT_RE = re.compile(
        r"\bdiscount(?:\s*\([^)]+\))?\s*[:\-]\s*[-]?([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    TOTAL_AMOUNT_RE = re.compile(
        r"\b(?:total\s+amount(?:\s+due)?|grand\s+total|amount\s+due|balance\s+due|(?<!sub)(?<!line\s)total)\s*[:\-]\s*([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    LINE_ITEM_RE = re.compile(
        r"^(.{3,55}?)\s{2,}(\d+(?:\.\d+)?)\s+[$€£₹]?\s*([\d,]+(?:\.\d{1,2})?)\s+[$€£₹]?\s*([\d,]+(?:\.\d{1,2})?)$"
    )

    def _extract_party_block(self, raw_text: str, headers: List[str]) -> Optional[Dict[str, str]]:
        lines = raw_text.splitlines()
        for idx, line in enumerate(lines):
            clean = line.strip()
            for hdr in headers:
                if re.match(rf"^{hdr}\s*[:\-]?\s*(.*)$", clean, re.IGNORECASE):
                    inline = re.sub(rf"^{hdr}\s*[:\-]?\s*", "", clean, flags=re.IGNORECASE).strip()
                    block_lines: List[str] = [inline] if inline else []
                    for next_line in lines[idx + 1 : idx + 5]:
                        nxt = next_line.strip()
                        if not nxt:
                            break
                        if re.match(
                            r"^(?:invoice|due|bill\s+to|ship\s+to|description|subtotal|tax|total|payment|tax\s*id)",
                            nxt,
                            re.IGNORECASE,
                        ):
                            break
                        block_lines.append(nxt)
                    if block_lines:
                        name = re.sub(
                            r"^(?:vendor|seller|supplier|customer|buyer)\s*[:\-]\s*",
                            "",
                            block_lines[0],
                            flags=re.IGNORECASE,
                        ).strip()
                        address_parts = [
                            b for b in block_lines[1:]
                            if not re.match(r"^(?:tax\s*id|gstin|vat|email|phone)\b", b, re.IGNORECASE)
                        ]
                        return {
                            "name": name,
                            "address": ", ".join(address_parts) if address_parts else "",
                            "raw": "\n".join(block_lines),
                        }
        return None

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []

        # 1. Core Invoice Identifiers
        inv_no = extract_labeled_pattern(
            raw_text,
            self.INVOICE_NO_RE,
            "invoice_number",
            self.extraction_method,
            confidence=0.95,
            validation_message="Valid invoice number format.",
        )
        if inv_no:
            results.append(inv_no)

        # 2. Dates & Cross-Date Validation
        inv_date_res = extract_labeled_pattern(
            raw_text,
            self.INVOICE_DATE_RE,
            "invoice_date",
            self.extraction_method,
            confidence=0.90,
        )
        parsed_inv_date = None
        if inv_date_res:
            parsed_inv_date = parse_date_iso(inv_date_res.extracted_value or "")
            if parsed_inv_date:
                inv_date_res.extracted_value = parsed_inv_date.isoformat()
                inv_date_res.is_validated = True
                inv_date_res.validation_message = "Valid ISO-normalized invoice date."
            else:
                inv_date_res.is_validated = False
                inv_date_res.needs_review = True
                inv_date_res.confidence_score = 0.45
                inv_date_res.validation_message = "Unrecognized invoice date format."
            results.append(inv_date_res)

        due_date_res = extract_labeled_pattern(
            raw_text,
            self.DUE_DATE_RE,
            "due_date",
            self.extraction_method,
            confidence=0.90,
        )
        if due_date_res:
            parsed_due = parse_date_iso(due_date_res.extracted_value or "")
            if parsed_due:
                due_date_res.extracted_value = parsed_due.isoformat()
                if parsed_inv_date and parsed_due < parsed_inv_date:
                    due_date_res.is_validated = False
                    due_date_res.needs_review = True
                    due_date_res.confidence_score = 0.50
                    due_date_res.validation_message = "Due date is earlier than invoice date."
                else:
                    due_date_res.is_validated = True
                    due_date_res.validation_message = "Valid invoice due date."
            else:
                due_date_res.is_validated = False
                due_date_res.needs_review = True
                due_date_res.confidence_score = 0.45
                due_date_res.validation_message = "Unrecognized due date format."
            results.append(due_date_res)

        # 3. Vendor & Customer Details
        vendor_block = self._extract_party_block(raw_text, ["vendor", "from", "seller", "supplier"])
        if vendor_block:
            results.append(
                build_result(
                    raw_text,
                    field_name="vendor_name",
                    extracted_value=vendor_block["name"],
                    original_value=vendor_block["raw"],
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Vendor name extracted from header block.",
                    extraction_method=self.extraction_method,
                )
            )
            if vendor_block["address"]:
                results.append(
                    build_result(
                        raw_text,
                        field_name="vendor_address",
                        extracted_value=vendor_block["address"],
                        original_value=vendor_block["raw"],
                        confidence_score=0.82,
                        is_validated=True,
                        validation_message="Vendor address extracted from vendor block.",
                        extraction_method=self.extraction_method,
                    )
                )
        else:
            v_name = extract_labeled_pattern(
                raw_text,
                self.VENDOR_NAME_RE,
                "vendor_name",
                self.extraction_method,
                confidence=0.85,
                validation_message="Vendor name extracted.",
            )
            if v_name:
                results.append(v_name)

        v_tax = extract_labeled_pattern(
            raw_text,
            self.VENDOR_TAX_RE,
            "vendor_tax_id",
            self.extraction_method,
            confidence=0.90,
            validation_message="Vendor tax identifier extracted.",
        )
        if v_tax:
            results.append(v_tax)

        customer_block = self._extract_party_block(raw_text, ["bill\\s+to", "customer", "billed\\s+to"])
        if customer_block:
            results.append(
                build_result(
                    raw_text,
                    field_name="customer_name",
                    extracted_value=customer_block["name"],
                    original_value=customer_block["raw"],
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Customer name extracted from Bill To block.",
                    extraction_method=self.extraction_method,
                )
            )
            if customer_block["address"]:
                results.append(
                    build_result(
                        raw_text,
                        field_name="customer_address",
                        extracted_value=customer_block["address"],
                        original_value=customer_block["raw"],
                        confidence_score=0.82,
                        is_validated=True,
                        validation_message="Customer address extracted from Bill To block.",
                        extraction_method=self.extraction_method,
                    )
                )

        c_tax = extract_labeled_pattern(
            raw_text,
            self.CUSTOMER_TAX_RE,
            "customer_tax_id",
            self.extraction_method,
            confidence=0.90,
            validation_message="Customer tax identifier extracted.",
        )
        if c_tax:
            results.append(c_tax)

        # 4. Currency & Payment Terms
        cur = detect_currency(raw_text)
        if cur:
            code, raw_sym, s, e = cur
            results.append(
                build_result(
                    raw_text,
                    field_name="currency",
                    extracted_value=code,
                    original_value=raw_sym,
                    confidence_score=0.92,
                    is_validated=True,
                    validation_message=f"Detected currency '{code}'.",
                    extraction_method=self.extraction_method,
                    match_span=(s, e),
                )
            )

        terms_res = extract_labeled_pattern(
            raw_text,
            self.PAYMENT_TERMS_RE,
            "payment_terms",
            self.extraction_method,
            confidence=0.88,
            validation_message="Payment terms extracted.",
        )
        if terms_res:
            results.append(terms_res)

        # 5. Line Items (Preserving Exact Order)
        line_items: List[Dict[str, Any]] = []
        raw_item_lines: List[str] = []
        for line in raw_text.splitlines():
            clean_line = line.strip()
            m_item = self.LINE_ITEM_RE.match(clean_line)
            if m_item:
                desc = m_item.group(1).strip()
                if desc.lower() in {"description", "item", "product", "service"}:
                    continue
                qty = parse_amount(m_item.group(2))
                unit_p = parse_amount(m_item.group(3))
                line_tot = parse_amount(m_item.group(4))
                if qty is not None and unit_p is not None and line_tot is not None:
                    line_items.append(
                        {
                            "description": desc,
                            "quantity": qty,
                            "unit_price": round(unit_p, 2),
                            "line_total": round(line_tot, 2),
                        }
                    )
                    raw_item_lines.append(clean_line)

        if line_items:
            line_math_ok = all(
                abs((item["quantity"] * item["unit_price"]) - item["line_total"]) <= 0.05
                for item in line_items
            )
            results.append(
                build_result(
                    raw_text,
                    field_name="line_items",
                    extracted_value=f"{len(line_items)} line item(s)",
                    original_value="\n".join(raw_item_lines),
                    confidence_score=0.90 if line_math_ok else 0.62,
                    is_validated=line_math_ok,
                    validation_message=(
                        f"Extracted {len(line_items)} ordered line item(s) with consistent qty x unit_price."
                        if line_math_ok
                        else "One or more line item totals do not match quantity x unit_price."
                    ),
                    extraction_method=self.extraction_method,
                    field_type="table",
                    structured_value=line_items,
                )
            )

        # 6. Financial Amounts & Reconciliation Validation
        sub_res = extract_labeled_pattern(raw_text, self.SUBTOTAL_RE, "subtotal", self.extraction_method, confidence=0.92)
        tax_res = extract_labeled_pattern(raw_text, self.TAX_AMOUNT_RE, "tax_amount", self.extraction_method, confidence=0.90)
        disc_res = extract_labeled_pattern(raw_text, self.DISCOUNT_RE, "discount", self.extraction_method, confidence=0.88)
        tot_res = extract_labeled_pattern(raw_text, self.TOTAL_AMOUNT_RE, "total_amount", self.extraction_method, confidence=0.94)

        sub_val = parse_amount(sub_res.extracted_value) if sub_res else None
        tax_val = parse_amount(tax_res.extracted_value) if tax_res else None
        disc_val = parse_amount(disc_res.extracted_value) if disc_res else None
        tot_val = parse_amount(tot_res.extracted_value) if tot_res else None

        if sub_res:
            if sub_val is not None:
                sub_res.extracted_value = f"{sub_val:.2f}"
                if line_items:
                    items_sum = round(sum(i["line_total"] for i in line_items), 2)
                    if abs(items_sum - sub_val) > 0.05:
                        sub_res.is_validated = False
                        sub_res.needs_review = True
                        sub_res.confidence_score = 0.55
                        sub_res.validation_message = (
                            f"Subtotal ({sub_val:.2f}) differs from sum of line items ({items_sum:.2f})."
                        )
                    else:
                        sub_res.validation_message = "Subtotal matches sum of line items."
                else:
                    sub_res.validation_message = "Valid numeric subtotal."
            results.append(sub_res)

        if tax_res:
            if tax_val is not None:
                tax_res.extracted_value = f"{tax_val:.2f}"
                tax_res.validation_message = "Valid numeric tax amount."
            results.append(tax_res)

        if disc_res:
            if disc_val is not None:
                disc_res.extracted_value = f"{abs(disc_val):.2f}"
                disc_res.validation_message = "Valid numeric discount amount."
            results.append(disc_res)

        if tot_res:
            if tot_val is not None:
                tot_res.extracted_value = f"{tot_val:.2f}"
                if sub_val is not None:
                    expected = round(sub_val + (tax_val or 0.0) - abs(disc_val or 0.0), 2)
                    if abs(expected - tot_val) <= 0.05:
                        tot_res.is_validated = True
                        tot_res.needs_review = False
                        tot_res.validation_message = (
                            f"Total ({tot_val:.2f}) reconciled with subtotal, tax, and discount."
                        )
                    else:
                        tot_res.is_validated = False
                        tot_res.needs_review = True
                        tot_res.confidence_score = 0.50
                        tot_res.validation_message = (
                            f"Total ({tot_val:.2f}) does not reconcile with expected ({expected:.2f})."
                        )
                else:
                    tot_res.validation_message = "Valid numeric total amount."
            else:
                tot_res.is_validated = False
                tot_res.needs_review = True
                tot_res.confidence_score = 0.45
                tot_res.validation_message = "Total amount is not a valid numeric value."
            results.append(tot_res)

        return results
