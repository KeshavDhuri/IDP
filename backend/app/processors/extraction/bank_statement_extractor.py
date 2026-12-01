"""
Bank Statement Specialized Extractor.
Extracts bank metadata, masked account number, statement period, currency,
opening/closing balances, totals, ordered transaction ledger, and performs
arithmetic balance reconciliation.
"""
import re
from typing import Any, Dict, List, Optional

from app.processors.extraction.base import (
    BaseDocumentExtractor,
    build_result,
    detect_currency,
    extract_labeled_pattern,
    mask_sensitive_identifier,
    parse_amount,
    parse_date_iso,
)
from app.processors.field_extractors.base import ExtractionResult


class BankStatementExtractor(BaseDocumentExtractor):
    """Deterministic extractor and ledger reconciliation validator for Bank Statements."""

    category = "bank_statement"
    extraction_method = "rule_based_bank_statement"

    BANK_LABEL_RE = re.compile(
        r"^[ \t]*(?:bank\s+name|financial\s+institution|credit\s+union|bank)\s*[:\-]\s*([A-Za-z0-9 \t&\.\-]{3,80}?)(?=[ \t]*(?:\n|$))",
        re.IGNORECASE | re.MULTILINE,
    )
    BANK_NAME_RE = re.compile(
        r"([A-Za-z0-9\s&\.\-]{3,60}?\b(?:bank|credit\s+union|financial)\b[^\n]{0,30})",
        re.IGNORECASE,
    )
    ACCOUNT_HOLDER_RE = re.compile(
        r"(?:account\s+holder|customer\s+name|name)\s*[:\-]\s*([A-Za-z\s\.\'-]{3,60})",
        re.IGNORECASE,
    )
    ACCOUNT_NO_RE = re.compile(
        r"(?:account\s*(?:number|no\.?)|a/c\s*(?:number|no\.?))\s*[:\-]?\s*([*X0-9\-]{4,28})",
        re.IGNORECASE,
    )
    PERIOD_RE = re.compile(
        r"(?:statement\s+period|period)\s*[:\-]\s*([^\n]{5,60})",
        re.IGNORECASE,
    )
    OPENING_BAL_RE = re.compile(
        r"(?:opening\s+balance|beginning\s+balance|balance\s+brought\s+forward)\s*[:\-]?\s*([$€£₹]?\s*[\d,]+\.\d{2})",
        re.IGNORECASE,
    )
    CLOSING_BAL_RE = re.compile(
        r"(?:closing\s+balance|ending\s+balance|balance\s+carried\s+forward)\s*[:\-]?\s*([$€£₹]?\s*[\d,]+\.\d{2})",
        re.IGNORECASE,
    )
    TOTAL_CREDITS_RE = re.compile(
        r"(?:total\s+credits?|total\s+deposits?)\s*[:\-]?\s*([$€£₹]?\s*[\d,]+\.\d{2})",
        re.IGNORECASE,
    )
    TOTAL_DEBITS_RE = re.compile(
        r"(?:total\s+debits?|total\s+withdrawals?)\s*[:\-]?\s*([$€£₹]?\s*[\d,]+\.\d{2})",
        re.IGNORECASE,
    )
    # Matches transaction rows like:
    # 2026-09-05   Payroll Deposit   REF-101   Credit   $2,500.00   $6,750.00
    # or 2026-09-12   Utility Wire Transfer   $180.25   $6,569.75
    TXN_WITH_TYPE_RE = re.compile(
        r"^(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\s{2,}(.{3,55}?)\s{2,}(?:([A-Z0-9\-]{4,20})\s{2,})?(debit|credit|dr|cr)\s+[$€£₹]?\s*([\d,]+\.\d{2})\s+[$€£₹]?\s*([\d,]+\.\d{2})$",
        re.IGNORECASE,
    )
    TXN_COLUMN_RE = re.compile(
        r"^(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\s{2,}(.{3,55}?)\s{2,}(?:([$€£₹]?\s*[\d,]+\.\d{2})|-)\s{2,}(?:([$€£₹]?\s*[\d,]+\.\d{2})|-)\s{2,}([$€£₹]?\s*[\d,]+\.\d{2})$"
    )

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []

        # 1. Bank Name (prefer explicit labeled line; ignore generic heading phrases)
        generic_headings = {
            "bank", "account", "checking", "savings", "statement",
            "monthly bank", "bank account", "bank statement",
        }
        bname_clean: Optional[str] = None
        bank_orig: Optional[str] = None
        bank_span: Optional[tuple] = None
        bank_conf = 0.88

        bank_label_m = self.BANK_LABEL_RE.search(raw_text)
        if bank_label_m:
            cand = re.sub(r"\s+", " ", bank_label_m.group(1)).strip(" :-")
            if len(cand) >= 4 and cand.lower() not in generic_headings:
                bname_clean = cand
                bank_orig = bank_label_m.group(0).strip()
                bank_span = (bank_label_m.start(), bank_label_m.end())
                bank_conf = 0.94

        if bname_clean is None:
            for bank_match in self.BANK_NAME_RE.finditer(raw_text):
                bname = re.sub(r"\s+", " ", bank_match.group(1)).strip(" :-")
                cand = re.sub(r"\bstatement\b.*", "", bname, flags=re.IGNORECASE).strip()
                if (
                    len(cand) >= 4
                    and cand.lower() not in generic_headings
                    and not cand.lower().startswith("monthly ")
                ):
                    bname_clean = cand
                    bank_orig = bank_match.group(0).strip()
                    bank_span = (bank_match.start(), bank_match.end())
                    break

        if bname_clean and bank_orig and bank_span is not None:
            results.append(
                build_result(
                    raw_text,
                    field_name="bank_name",
                    extracted_value=bname_clean,
                    original_value=bank_orig,
                    confidence_score=bank_conf,
                    is_validated=True,
                    validation_message="Bank name extracted from header.",
                    extraction_method=self.extraction_method,
                    match_span=bank_span,
                )
            )

        # 2. Account Holder
        holder_res = extract_labeled_pattern(
            raw_text, self.ACCOUNT_HOLDER_RE, "account_holder", self.extraction_method,
            confidence=0.88, validation_message="Account holder name extracted.",
            normalizer=lambda v: " ".join(w.capitalize() for w in v.split()),
        )
        if holder_res:
            results.append(holder_res)

        # 3. Masked Account Number (NEVER expose complete account number)
        acct_match = self.ACCOUNT_NO_RE.search(raw_text)
        if acct_match:
            raw_acct = acct_match.group(1).strip()
            masked_acct = mask_sensitive_identifier(raw_acct, visible_last=4)
            results.append(
                build_result(
                    raw_text,
                    field_name="account_number",
                    extracted_value=masked_acct,
                    original_value=masked_acct,
                    confidence_score=0.92,
                    is_validated=len(masked_acct) >= 4,
                    validation_message="Account number masked to last 4 characters for security.",
                    extraction_method=self.extraction_method,
                    match_span=(acct_match.start(), acct_match.end()),
                    is_sensitive=True,
                )
            )

        # 4. Statement Period & Currency
        period_res = extract_labeled_pattern(
            raw_text, self.PERIOD_RE, "statement_period", self.extraction_method,
            confidence=0.90, validation_message="Statement period extracted.",
        )
        if period_res:
            results.append(period_res)

        cur = detect_currency(raw_text)
        if cur:
            code, sym, s, e = cur
            results.append(
                build_result(
                    raw_text,
                    field_name="currency",
                    extracted_value=code,
                    original_value=sym,
                    confidence_score=0.92,
                    is_validated=True,
                    validation_message=f"Detected currency '{code}'.",
                    extraction_method=self.extraction_method,
                    match_span=(s, e),
                )
            )

        # 5. Ordered Transactions Table
        transactions: List[Dict[str, Any]] = []
        raw_txn_lines: List[str] = []
        for line in raw_text.splitlines():
            clean = line.strip()
            if not clean:
                continue

            m_type = self.TXN_WITH_TYPE_RE.match(clean)
            if m_type:
                dt = parse_date_iso(m_type.group(1))
                desc = m_type.group(2).strip()
                ref = m_type.group(3).strip() if m_type.group(3) else None
                kind = m_type.group(4).lower()
                amt = parse_amount(m_type.group(5))
                bal = parse_amount(m_type.group(6))
                if amt is not None and bal is not None:
                    is_credit = kind in {"credit", "cr"}
                    transactions.append({
                        "transaction_date": dt.isoformat() if dt else m_type.group(1),
                        "description": desc,
                        "reference": ref,
                        "debit_amount": 0.0 if is_credit else round(abs(amt), 2),
                        "credit_amount": round(abs(amt), 2) if is_credit else 0.0,
                        "running_balance": round(bal, 2),
                    })
                    raw_txn_lines.append(clean)
                continue

            # Columnar Debit / Credit / Balance (using original line spacing for empty debit/credit detection)
            m_col = re.match(
                r"^(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\s+(.+?)\s{2,}(.+)$",
                clean,
            )
            if m_col:
                dt = parse_date_iso(m_col.group(1))
                desc_part = m_col.group(2).strip()
                tail = m_col.group(3)
                # Extract numeric amounts from tail; if 2 amounts + keyword hint or column offset
                amounts = re.findall(r"[$€£₹]?\s*[\d,]+\.\d{2}", tail)
                if len(amounts) == 3:
                    deb = parse_amount(amounts[0]) or 0.0
                    cred = parse_amount(amounts[1]) or 0.0
                    bal = parse_amount(amounts[2])
                    if bal is not None:
                        transactions.append({
                            "transaction_date": dt.isoformat() if dt else m_col.group(1),
                            "description": desc_part,
                            "reference": None,
                            "debit_amount": round(abs(deb), 2),
                            "credit_amount": round(abs(cred), 2),
                            "running_balance": round(bal, 2),
                        })
                        raw_txn_lines.append(clean)
                elif len(amounts) == 2:
                    amt = parse_amount(amounts[0])
                    bal = parse_amount(amounts[1])
                    if amt is not None and bal is not None:
                        # Infer debit vs credit from spacing or description keywords
                        is_credit = any(
                            kw in desc_part.lower()
                            for kw in ("deposit", "payroll", "credit", "refund", "interest", "salary")
                        )
                        transactions.append({
                            "transaction_date": dt.isoformat() if dt else m_col.group(1),
                            "description": desc_part,
                            "reference": None,
                            "debit_amount": 0.0 if is_credit else round(abs(amt), 2),
                            "credit_amount": round(abs(amt), 2) if is_credit else 0.0,
                            "running_balance": round(bal, 2),
                        })
                        raw_txn_lines.append(clean)

        if transactions:
            results.append(
                build_result(
                    raw_text,
                    field_name="transactions",
                    extracted_value=f"{len(transactions)} transaction(s)",
                    original_value="\n".join(raw_txn_lines),
                    confidence_score=0.90,
                    is_validated=True,
                    validation_message=f"Extracted {len(transactions)} ordered transaction(s).",
                    extraction_method=self.extraction_method,
                    field_type="table",
                    structured_value=transactions,
                )
            )

        # 6. Balances & Reconciliation
        open_res = extract_labeled_pattern(raw_text, self.OPENING_BAL_RE, "opening_balance", self.extraction_method, confidence=0.93)
        close_res = extract_labeled_pattern(raw_text, self.CLOSING_BAL_RE, "closing_balance", self.extraction_method, confidence=0.93)
        tot_cred_res = extract_labeled_pattern(raw_text, self.TOTAL_CREDITS_RE, "total_credits", self.extraction_method, confidence=0.90)
        tot_deb_res = extract_labeled_pattern(raw_text, self.TOTAL_DEBITS_RE, "total_debits", self.extraction_method, confidence=0.90)

        open_val = parse_amount(open_res.extracted_value) if open_res else None
        close_val = parse_amount(close_res.extracted_value) if close_res else None
        cred_val = parse_amount(tot_cred_res.extracted_value) if tot_cred_res else None
        deb_val = parse_amount(tot_deb_res.extracted_value) if tot_deb_res else None

        # Derive total_credits / total_debits from transactions if not explicitly labeled
        if cred_val is None and transactions:
            cred_val = round(sum(t["credit_amount"] for t in transactions), 2)
            tot_cred_res = build_result(
                raw_text,
                field_name="total_credits",
                extracted_value=f"{cred_val:.2f}",
                original_value=f"{cred_val:.2f}",
                confidence_score=0.86,
                is_validated=True,
                validation_message="Total credits summed from extracted transaction ledger.",
                extraction_method=self.extraction_method,
            )

        if deb_val is None and transactions:
            deb_val = round(sum(t["debit_amount"] for t in transactions), 2)
            tot_deb_res = build_result(
                raw_text,
                field_name="total_debits",
                extracted_value=f"{deb_val:.2f}",
                original_value=f"{deb_val:.2f}",
                confidence_score=0.86,
                is_validated=True,
                validation_message="Total debits summed from extracted transaction ledger.",
                extraction_method=self.extraction_method,
            )

        if open_res:
            if open_val is not None:
                open_res.extracted_value = f"{open_val:.2f}"
                open_res.validation_message = "Valid numeric opening balance."
            results.append(open_res)

        if tot_cred_res:
            if cred_val is not None:
                tot_cred_res.extracted_value = f"{abs(cred_val):.2f}"
            results.append(tot_cred_res)

        if tot_deb_res:
            if deb_val is not None:
                tot_deb_res.extracted_value = f"{abs(deb_val):.2f}"
            results.append(tot_deb_res)

        if close_res:
            if close_val is not None:
                close_res.extracted_value = f"{close_val:.2f}"
                if open_val is not None and cred_val is not None and deb_val is not None:
                    expected_close = round(open_val + abs(cred_val) - abs(deb_val), 2)
                    if abs(expected_close - close_val) <= 0.05:
                        close_res.is_validated = True
                        close_res.needs_review = False
                        close_res.validation_message = (
                            f"Closing balance ({close_val:.2f}) reconciled with opening balance, credits, and debits."
                        )
                    else:
                        close_res.is_validated = False
                        close_res.needs_review = True
                        close_res.confidence_score = 0.50
                        close_res.validation_message = (
                            f"Closing balance ({close_val:.2f}) does not reconcile with expected ({expected_close:.2f})."
                        )
                else:
                    close_res.validation_message = "Valid numeric closing balance."
            results.append(close_res)

        return results

