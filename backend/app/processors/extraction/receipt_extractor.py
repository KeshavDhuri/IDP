"""
Receipt Specialized Extractor.
Extracts merchant metadata, receipt number, transaction timestamp, payment method,
currency, ordered purchased items, tax, discount, and total with reconciliation checks.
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


class ReceiptExtractor(BaseDocumentExtractor):
    """Deterministic extractor and reconciliation validator for Receipts."""

    category = "receipt"
    extraction_method = "rule_based_receipt"

    MERCHANT_RE = re.compile(r"merchant\s*[:\-]\s*([^\n]{2,80})", re.IGNORECASE)
    MERCHANT_ADDR_RE = re.compile(r"(?:merchant\s+address|store\s+address|address)\s*[:\-]\s*([^\n]{4,100})", re.IGNORECASE)
    RECEIPT_NO_RE = re.compile(r"receipt\s*(?:number|no\.?|#)\s*[:\-]?\s*([A-Z0-9\-_]{2,40})", re.IGNORECASE)
    DATE_RE = re.compile(r"(?:transaction\s+date|date)\s*[:\-]\s*([A-Za-z0-9,/\-\s]{6,25}?)(?=\s+\d{1,2}:\d{2}|\n|$)", re.IGNORECASE)
    TIME_RE = re.compile(r"(?:transaction\s+time|time|\b)(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)\b", re.IGNORECASE)
    PAYMENT_METHOD_RE = re.compile(r"payment\s+method\s*[:\-]\s*([^\n]{2,60})", re.IGNORECASE)
    TAX_RE = re.compile(r"(?:sales\s+tax|tax|vat|gst)\s*[:\-]?\s*([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
    DISCOUNT_RE = re.compile(r"discount\s*[:\-]?\s*[-]?([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
    TOTAL_RE = re.compile(
        r"(?:amount\s+paid|total\s+paid|grand\s+total|total\s+amount(?:\s+due)?|(?<!sub)(?<!line\s)\btotal)\s*[:\-]?\s*([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    # Matches either "Coffee Beans   2   $7.25   $14.50" or "Organic Coffee Beans   $14.50"
    ITEM_QTY_PRICE_RE = re.compile(
        r"^(.{2,45}?)\s{2,}(\d+(?:\.\d+)?)\s+[$€£₹]?\s*([\d,]+(?:\.\d{1,2})?)\s+[$€£₹]?\s*([\d,]+(?:\.\d{1,2})?)$"
    )
    ITEM_SIMPLE_RE = re.compile(
        r"^([A-Za-z][A-Za-z0-9\s\-\&\./]{2,45}?)\s{2,}[$€£₹]?\s*([\d,]+\.\d{2})$"
    )

    SKIP_ITEM_WORDS = {"subtotal", "sub-total", "tax", "sales tax", "discount", "total", "amount paid", "total paid", "change due", "tip"}

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []

        merchant_res = extract_labeled_pattern(
            raw_text, self.MERCHANT_RE, "merchant_name", self.extraction_method,
            confidence=0.92, validation_message="Merchant name extracted.",
        )
        if merchant_res:
            results.append(merchant_res)

        addr_res = extract_labeled_pattern(
            raw_text, self.MERCHANT_ADDR_RE, "merchant_address", self.extraction_method,
            confidence=0.85, validation_message="Merchant address extracted.",
        )
        if addr_res:
            results.append(addr_res)

        rcp_res = extract_labeled_pattern(
            raw_text, self.RECEIPT_NO_RE, "receipt_number", self.extraction_method,
            confidence=0.95, validation_message="Valid receipt number extracted.",
        )
        if rcp_res:
            results.append(rcp_res)

        date_res = extract_labeled_pattern(
            raw_text, self.DATE_RE, "transaction_date", self.extraction_method, confidence=0.90,
        )
        if date_res:
            parsed = parse_date_iso(date_res.extracted_value or "")
            if parsed:
                date_res.extracted_value = parsed.isoformat()
                date_res.is_validated = True
                date_res.validation_message = "Valid transaction date."
            else:
                date_res.is_validated = False
                date_res.needs_review = True
                date_res.confidence_score = 0.50
                date_res.validation_message = "Unrecognized transaction date format."
            results.append(date_res)

        time_match = self.TIME_RE.search(raw_text)
        if time_match:
            results.append(
                build_result(
                    raw_text,
                    field_name="transaction_time",
                    extracted_value=time_match.group(1).strip(),
                    original_value=time_match.group(0).strip(),
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Transaction time extracted.",
                    extraction_method=self.extraction_method,
                    match_span=(time_match.start(), time_match.end()),
                )
            )

        pm_res = extract_labeled_pattern(
            raw_text, self.PAYMENT_METHOD_RE, "payment_method", self.extraction_method,
            confidence=0.90, validation_message="Payment method extracted.",
        )
        if pm_res:
            results.append(pm_res)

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

        # Purchased Items (Ordered)
        purchased_items: List[Dict[str, Any]] = []
        raw_lines: List[str] = []
        for line in raw_text.splitlines():
            clean = line.strip()
            if not clean:
                continue
            m_full = self.ITEM_QTY_PRICE_RE.match(clean)
            if m_full:
                name = m_full.group(1).strip()
                if name.lower() in self.SKIP_ITEM_WORDS:
                    continue
                qty = parse_amount(m_full.group(2))
                unit_p = parse_amount(m_full.group(3))
                tot_p = parse_amount(m_full.group(4))
                if qty is not None and unit_p is not None and tot_p is not None:
                    purchased_items.append({
                        "item_name": name,
                        "quantity": qty,
                        "unit_price": round(unit_p, 2),
                        "item_total": round(tot_p, 2),
                    })
                    raw_lines.append(clean)
                continue

            m_simple = self.ITEM_SIMPLE_RE.match(clean)
            if m_simple:
                name = m_simple.group(1).strip()
                if name.lower() in self.SKIP_ITEM_WORDS or ":" in name:
                    continue
                price = parse_amount(m_simple.group(2))
                if price is not None:
                    purchased_items.append({
                        "item_name": name,
                        "quantity": 1,
                        "unit_price": round(price, 2),
                        "item_total": round(price, 2),
                    })
                    raw_lines.append(clean)

        if purchased_items:
            results.append(
                build_result(
                    raw_text,
                    field_name="purchased_items",
                    extracted_value=f"{len(purchased_items)} purchased item(s)",
                    original_value="\n".join(raw_lines),
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message=f"Extracted {len(purchased_items)} ordered purchased item(s).",
                    extraction_method=self.extraction_method,
                    field_type="table",
                    structured_value=purchased_items,
                )
            )

        tax_res = extract_labeled_pattern(raw_text, self.TAX_RE, "tax_amount", self.extraction_method, confidence=0.90)
        disc_res = extract_labeled_pattern(raw_text, self.DISCOUNT_RE, "discount", self.extraction_method, confidence=0.88)
        tot_res = extract_labeled_pattern(raw_text, self.TOTAL_RE, "total_amount", self.extraction_method, confidence=0.93)

        tax_val = parse_amount(tax_res.extracted_value) if tax_res else None
        disc_val = parse_amount(disc_res.extracted_value) if disc_res else None
        tot_val = parse_amount(tot_res.extracted_value) if tot_res else None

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
                if purchased_items:
                    items_sum = round(sum(i["item_total"] for i in purchased_items), 2)
                    expected = round(items_sum + (tax_val or 0.0) - abs(disc_val or 0.0), 2)
                    if abs(expected - tot_val) <= 0.05:
                        tot_res.is_validated = True
                        tot_res.needs_review = False
                        tot_res.validation_message = (
                            f"Total ({tot_val:.2f}) reconciled with purchased items, tax, and discount."
                        )
                    else:
                        tot_res.is_validated = False
                        tot_res.needs_review = True
                        tot_res.confidence_score = 0.50
                        tot_res.validation_message = (
                            f"Receipt total ({tot_val:.2f}) differs from item sum + tax - discount ({expected:.2f})."
                        )
                else:
                    tot_res.validation_message = "Valid numeric total amount."
            results.append(tot_res)

        return results

