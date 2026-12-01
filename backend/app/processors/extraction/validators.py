"""
Shared Domain Validation and Reconciliation Layer (Phase 13.7).

Provides unified post-extraction validation across deterministic, AI-assisted,
and hybrid merged `ExtractionResult` collections for all eight supported categories.
Never fabricates missing values to force arithmetic reconciliation, preserves
original values and provenance, and distinguishes warnings from hard failures.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings
from app.processors.extraction.base import (
    mask_sensitive_identifier,
    parse_amount_decimal,
    parse_date_iso,
)
from app.processors.extraction.evidence_verifier import clamp_confidence
from app.processors.field_extractors.base import ExtractionResult

MONEY_TOLERANCE = Decimal("0.05")
CENT_QUANT = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(CENT_QUANT, rounding=ROUND_HALF_UP)

settings = get_settings()

YEAR_RANGE_RE = re.compile(r"\b((?:19|20)\d{2})\s*(?:-|–|to)\s*((?:19|20)\d{2}|Present|Current|Ongoing)\b", re.IGNORECASE)


@dataclass
class ValidationReport:
    """Result of shared domain validation across merged field candidates."""
    results: List[ExtractionResult] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


class SharedDomainValidator:
    """
    Runs category-specific cross-field validation and arithmetic reconciliation
    uniformly on deterministic, AI, and hybrid extraction results.
    """

    @staticmethod
    def _fail(res: ExtractionResult, message: str, *, confidence_cap: float = 0.50) -> None:
        res.is_validated = False
        res.needs_review = True
        res.confidence_score = clamp_confidence(min(res.confidence_score, confidence_cap))
        res.validation_message = message

    @staticmethod
    def _warn(res: ExtractionResult, message: str, *, warnings: List[str], confidence_cap: float = 0.65) -> None:
        res.needs_review = True
        res.confidence_score = clamp_confidence(min(res.confidence_score, confidence_cap))
        res.validation_message = message
        warnings.append(message)

    @staticmethod
    def _pass_reconciled(res: ExtractionResult, message: str) -> None:
        threshold = float(get_settings().DEFAULT_CONFIDENCE_THRESHOLD)
        # Do not promote ungrounded / low-confidence fields (e.g. 0.00 synthetic AI defaults) via coincidence
        if res.extraction_method == "hybrid_conflict" or not res.is_validated or res.confidence_score < threshold:
            return
        res.is_validated = True
        res.needs_review = False
        res.validation_message = message

    @staticmethod
    def _by_name(results: List[ExtractionResult]) -> Dict[str, ExtractionResult]:
        return {r.field_name: r for r in results}

    def _validate_non_negative_amount(self, res: Optional[ExtractionResult], label: str, errors: List[str]) -> Optional[Decimal]:
        if res is None:
            return None
        val = parse_amount_decimal(res.extracted_value or "")
        if val is None:
            self._fail(res, f"{label} is not a valid numeric value.", confidence_cap=0.45)
            errors.append(res.validation_message or "")
            return None
        if val < Decimal("0"):
            self._fail(res, f"{label} cannot be negative ({_q2(val):.2f}).", confidence_cap=0.45)
            errors.append(res.validation_message or "")
            return val
        res.extracted_value = f"{_q2(val):.2f}"
        return val

    def _validate_iso_date(self, res: Optional[ExtractionResult], label: str, errors: List[str]) -> Optional[date]:
        if res is None:
            return None
        dt = parse_date_iso(res.extracted_value or "")
        if dt is None:
            self._fail(res, f"Unrecognized {label.lower()} format.", confidence_cap=0.45)
            errors.append(res.validation_message or "")
            return None
        res.extracted_value = dt.isoformat()
        return dt

    def _validate_invoice(self, results: List[ExtractionResult], warnings: List[str], errors: List[str]) -> None:
        by_name = self._by_name(results)

        inv_date = self._validate_iso_date(by_name.get("invoice_date"), "Invoice date", errors)
        due_res = by_name.get("due_date")
        due_date = self._validate_iso_date(due_res, "Due date", errors)
        if due_res and inv_date and due_date and due_date < inv_date:
            self._fail(due_res, "Due date is earlier than invoice date.", confidence_cap=0.50)
            errors.append("Due date is earlier than invoice date.")

        cur_res = by_name.get("currency")
        if cur_res and cur_res.extracted_value:
            code = cur_res.extracted_value.strip().upper()
            cur_res.extracted_value = code
            if not re.match(r"^[A-Z]{3}$", code):
                self._warn(cur_res, f"Non-standard currency code '{code}'.", warnings=warnings, confidence_cap=0.65)

        line_res = by_name.get("line_items")
        line_items: List[Dict] = []
        if line_res and isinstance(line_res.structured_value, list):
            line_items = [r for r in line_res.structured_value if isinstance(r, dict)]
            math_issues = 0
            for item in line_items:
                qty = parse_amount_decimal(item.get("quantity", ""))
                unit_p = parse_amount_decimal(item.get("unit_price", ""))
                line_tot = parse_amount_decimal(item.get("line_total", ""))
                if qty is not None and unit_p is not None and line_tot is not None:
                    if abs((qty * unit_p) - line_tot) > MONEY_TOLERANCE:
                        math_issues += 1
            if math_issues > 0:
                msg = "One or more line item totals do not match quantity x unit_price."
                self._fail(line_res, msg, confidence_cap=0.62)
                warnings.append(msg)

        sub_res = by_name.get("subtotal")
        tax_res = by_name.get("tax_amount")
        disc_res = by_name.get("discount")
        tot_res = by_name.get("total_amount")

        sub_val = self._validate_non_negative_amount(sub_res, "Subtotal", errors)
        tax_val = self._validate_non_negative_amount(tax_res, "Tax amount", errors)
        disc_val = self._validate_non_negative_amount(disc_res, "Discount", errors)
        tot_val = self._validate_non_negative_amount(tot_res, "Total amount", errors)

        zero = Decimal("0.00")
        if sub_res and sub_val is not None and sub_val >= zero and line_items:
            line_totals = [parse_amount_decimal(i.get("line_total", "")) for i in line_items]
            if all(lt is not None for lt in line_totals):
                items_sum = _q2(sum((lt for lt in line_totals if lt is not None), zero))
                if abs(items_sum - sub_val) > MONEY_TOLERANCE:
                    msg = f"Subtotal ({_q2(sub_val):.2f}) differs from sum of line items ({items_sum:.2f})."
                    self._fail(sub_res, msg, confidence_cap=0.55)
                    errors.append(msg)
                elif sub_res.is_validated:
                    self._pass_reconciled(sub_res, "Subtotal matches sum of line items.")

        if tot_res and tot_val is not None and tot_val >= zero and sub_val is not None and sub_val >= zero:
            expected = _q2(sub_val + (tax_val if tax_val is not None else zero) - abs(disc_val if disc_val is not None else zero))
            if abs(expected - tot_val) <= MONEY_TOLERANCE:
                if tot_res.extraction_method != "hybrid_conflict" and (sub_res is None or sub_res.is_validated):
                    self._pass_reconciled(
                        tot_res,
                        f"Total ({_q2(tot_val):.2f}) reconciled with subtotal, tax, and discount.",
                    )
            else:
                msg = f"Total ({_q2(tot_val):.2f}) does not reconcile with expected ({expected:.2f})."
                self._fail(tot_res, msg, confidence_cap=0.50)
                errors.append(msg)

    def _validate_receipt(self, results: List[ExtractionResult], warnings: List[str], errors: List[str]) -> None:
        by_name = self._by_name(results)
        self._validate_iso_date(by_name.get("transaction_date"), "Transaction date", errors)

        items_res = by_name.get("purchased_items")
        items: List[Dict] = []
        if items_res and isinstance(items_res.structured_value, list):
            items = [r for r in items_res.structured_value if isinstance(r, dict)]
            item_math_issues = 0
            for it in items:
                qty = parse_amount_decimal(it.get("quantity", ""))
                unit_p = parse_amount_decimal(it.get("unit_price", ""))
                tot_p = parse_amount_decimal(it.get("item_total", ""))
                if qty is not None and unit_p is not None and tot_p is not None:
                    if abs((qty * unit_p) - tot_p) > MONEY_TOLERANCE:
                        item_math_issues += 1
            if item_math_issues > 0:
                self._warn(
                    items_res,
                    "One or more receipt items do not match quantity x unit_price.",
                    warnings=warnings,
                    confidence_cap=0.62,
                )

        tax_val = self._validate_non_negative_amount(by_name.get("tax_amount"), "Tax amount", errors)
        disc_val = self._validate_non_negative_amount(by_name.get("discount"), "Discount", errors)
        tot_res = by_name.get("total_amount")
        tot_val = self._validate_non_negative_amount(tot_res, "Total amount", errors)

        zero = Decimal("0.00")
        if tot_res and tot_val is not None and tot_val >= zero and items:
            item_totals = [parse_amount_decimal(i.get("item_total", "")) for i in items]
            if all(it is not None for it in item_totals):
                items_sum = _q2(sum((it for it in item_totals if it is not None), zero))
                expected = _q2(items_sum + (tax_val if tax_val is not None else zero) - abs(disc_val if disc_val is not None else zero))
                if abs(expected - tot_val) <= MONEY_TOLERANCE:
                    if tot_res.extraction_method != "hybrid_conflict":
                        self._pass_reconciled(
                            tot_res,
                            f"Total ({_q2(tot_val):.2f}) reconciled with purchased items, tax, and discount.",
                        )
                else:
                    msg = f"Receipt total ({_q2(tot_val):.2f}) differs from item sum + tax - discount ({expected:.2f})."
                    self._fail(tot_res, msg, confidence_cap=0.50)
                    errors.append(msg)

    def _validate_bank_statement(self, results: List[ExtractionResult], warnings: List[str], errors: List[str]) -> None:
        by_name = self._by_name(results)

        acct_res = by_name.get("account_number")
        if acct_res and acct_res.extracted_value:
            acct_res.is_sensitive = True
            if not acct_res.extracted_value.startswith("*"):
                acct_res.extracted_value = mask_sensitive_identifier(acct_res.extracted_value)
                acct_res.original_value = acct_res.extracted_value
            if len(acct_res.extracted_value) < 4:
                self._fail(acct_res, "Masked account number appears incomplete.", confidence_cap=0.50)
                errors.append(acct_res.validation_message or "")

        open_res = by_name.get("opening_balance")
        close_res = by_name.get("closing_balance")
        cred_res = by_name.get("total_credits")
        deb_res = by_name.get("total_debits")

        open_val = parse_amount_decimal(open_res.extracted_value or "") if open_res else None
        if open_res and open_val is None:
            self._fail(open_res, "Opening balance is not numeric.", confidence_cap=0.45)
        elif open_res and open_val is not None:
            open_res.extracted_value = f"{_q2(open_val):.2f}"

        cred_val = self._validate_non_negative_amount(cred_res, "Total credits", errors)
        deb_val = self._validate_non_negative_amount(deb_res, "Total debits", errors)
        close_val = parse_amount_decimal(close_res.extracted_value or "") if close_res else None
        if close_res and close_val is None:
            self._fail(close_res, "Closing balance is not numeric.", confidence_cap=0.45)
        elif close_res and close_val is not None:
            close_res.extracted_value = f"{_q2(close_val):.2f}"

        # Running balance progression consistency warning across ledger rows
        zero = Decimal("0.00")
        txn_res = by_name.get("transactions")
        if txn_res and isinstance(txn_res.structured_value, list):
            txns = [t for t in txn_res.structured_value if isinstance(t, dict)]
            ledger_mismatches = 0
            for idx in range(1, len(txns)):
                prev_bal = parse_amount_decimal(txns[idx - 1].get("running_balance", ""))
                cur_bal = parse_amount_decimal(txns[idx].get("running_balance", ""))
                deb = parse_amount_decimal(txns[idx].get("debit_amount", 0)) or zero
                cred = parse_amount_decimal(txns[idx].get("credit_amount", 0)) or zero
                if prev_bal is not None and cur_bal is not None:
                    if abs((prev_bal + cred - deb) - cur_bal) > MONEY_TOLERANCE:
                        ledger_mismatches += 1
            if ledger_mismatches > 0:
                self._warn(
                    txn_res,
                    f"{ledger_mismatches} transaction row(s) show running-balance progression discrepancy.",
                    warnings=warnings,
                    confidence_cap=0.65,
                )

        if close_res and close_val is not None and open_val is not None and cred_val is not None and deb_val is not None:
            expected_close = _q2(open_val + abs(cred_val) - abs(deb_val))
            if abs(expected_close - close_val) <= MONEY_TOLERANCE:
                if close_res.extraction_method != "hybrid_conflict":
                    self._pass_reconciled(
                        close_res,
                        f"Closing balance ({_q2(close_val):.2f}) reconciled with opening balance, credits, and debits.",
                    )
            else:
                msg = f"Closing balance ({_q2(close_val):.2f}) does not reconcile with expected ({expected_close:.2f})."
                self._fail(close_res, msg, confidence_cap=0.50)
                errors.append(msg)

    def _validate_identity_document(self, results: List[ExtractionResult], warnings: List[str], errors: List[str]) -> None:
        by_name = self._by_name(results)

        doc_no_res = by_name.get("document_number")
        if doc_no_res and doc_no_res.extracted_value:
            doc_no_res.is_sensitive = True
            if not doc_no_res.extracted_value.startswith("*"):
                doc_no_res.extracted_value = mask_sensitive_identifier(doc_no_res.extracted_value)
                doc_no_res.original_value = doc_no_res.extracted_value

        dob_res = by_name.get("date_of_birth")
        parsed_dob = self._validate_iso_date(dob_res, "Date of birth", errors)
        if dob_res and parsed_dob is not None and parsed_dob >= date.today():
            msg = "Invalid or future date of birth."
            self._fail(dob_res, msg, confidence_cap=0.45)
            errors.append(msg)

        issue_res = by_name.get("issue_date")
        parsed_issue = self._validate_iso_date(issue_res, "Issue date", errors)
        if issue_res and parsed_issue and parsed_dob and parsed_issue <= parsed_dob:
            msg = "Issue date cannot precede date of birth."
            self._fail(issue_res, msg, confidence_cap=0.45)
            errors.append(msg)

        exp_res = by_name.get("expiry_date")
        parsed_exp = self._validate_iso_date(exp_res, "Expiry date", errors)
        if exp_res and parsed_exp:
            if parsed_issue and parsed_exp <= parsed_issue:
                msg = "Expiry date must be after issue date."
                self._fail(exp_res, msg, confidence_cap=0.45)
                errors.append(msg)
            elif parsed_exp < date.today():
                msg = "Document expiry date is in the past (expired)."
                self._fail(exp_res, msg, confidence_cap=0.65)
                warnings.append(msg)

    def _validate_academic_and_resume(
        self,
        results: List[ExtractionResult],
        warnings: List[str],
        errors: List[str],
        *,
        is_academic: bool = False,
    ) -> None:
        by_name = self._by_name(results)

        cgpa_res = by_name.get("cgpa")
        cgpa_val: Optional[float] = None
        if cgpa_res and cgpa_res.extracted_value:
            try:
                cgpa_val = float(cgpa_res.extracted_value)
                if not (0.0 <= cgpa_val <= 10.0):
                    msg = f"CGPA score {cgpa_val} is out of valid range (0.0 to 10.0)."
                    self._fail(cgpa_res, msg, confidence_cap=0.40)
                    errors.append(msg)
            except ValueError:
                self._fail(cgpa_res, "CGPA must be a valid decimal number.", confidence_cap=0.40)
                errors.append("CGPA must be a valid decimal number.")

        pct_res = by_name.get("percentage")
        pct_val: Optional[float] = None
        if pct_res and pct_res.extracted_value:
            try:
                pct_val = float(pct_res.extracted_value.rstrip("%").strip())
                if not (0.0 <= pct_val <= 100.0):
                    msg = f"Percentage {pct_val} is out of valid range (0.0 to 100.0)."
                    self._fail(pct_res, msg, confidence_cap=0.40)
                    errors.append(msg)
            except ValueError:
                self._fail(pct_res, "Percentage must be a valid numeric score.", confidence_cap=0.40)
                errors.append("Percentage must be a valid numeric score.")

        if is_academic and cgpa_res and pct_res and cgpa_val is not None and pct_val is not None:
            if 0.0 <= cgpa_val <= 10.0 and 0.0 <= pct_val <= 100.0 and abs((cgpa_val * 10.0) - pct_val) > 35.0:
                self._warn(
                    pct_res,
                    f"Percentage ({pct_val}%) appears inconsistent with CGPA ({cgpa_val}); please review.",
                    warnings=warnings,
                    confidence_cap=0.65,
                )

        grad_res = by_name.get("graduation_year")
        if grad_res and grad_res.extracted_value:
            try:
                year = int(grad_res.extracted_value)
                if not (1970 <= year <= 2035):
                    msg = f"Year {year} is out of realistic calendar bounds (1970-2035)."
                    self._fail(grad_res, msg, confidence_cap=0.45)
                    errors.append(msg)
            except ValueError:
                self._fail(grad_res, "Graduation year must be a 4-digit integer.", confidence_cap=0.45)
                errors.append("Graduation year must be a 4-digit integer.")

        self._validate_common_contact_fields(by_name, warnings, errors)

        # Resume date range start <= end validation
        emp_dates = by_name.get("employment_dates")
        if emp_dates and isinstance(emp_dates.structured_value, list):
            for rng in emp_dates.structured_value:
                m = YEAR_RANGE_RE.search(str(rng))
                if m:
                    start_y = int(m.group(1))
                    end_raw = m.group(2)
                    if end_raw.isdigit() and int(end_raw) < start_y:
                        msg = f"Invalid employment date range '{rng}': end year precedes start year."
                        self._fail(emp_dates, msg, confidence_cap=0.50)
                        errors.append(msg)
                        break

    def _validate_common_contact_fields(
        self,
        by_name: Dict[str, ExtractionResult],
        warnings: List[str],
        errors: List[str],
    ) -> None:
        email_res = by_name.get("email")
        if email_res and email_res.extracted_value:
            val = email_res.extracted_value.strip()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$", val):
                self._fail(email_res, "Malformed email domain structure.", confidence_cap=0.50)
                errors.append("Malformed email domain structure.")

        phone_res = by_name.get("phone")
        if phone_res and phone_res.extracted_value:
            digits = re.sub(r"\D", "", phone_res.extracted_value)
            if not (10 <= len(digits) <= 15):
                self._fail(phone_res, "Invalid digit count for telephone number.", confidence_cap=0.50)
                errors.append("Invalid digit count for telephone number.")

    def _validate_legal_document(self, results: List[ExtractionResult], warnings: List[str], errors: List[str]) -> None:
        by_name = self._by_name(results)

        eff_date = self._validate_iso_date(by_name.get("effective_date"), "Effective date", errors)
        self._validate_iso_date(by_name.get("execution_date"), "Execution date", errors)
        exp_res = by_name.get("expiry_date")
        exp_date = self._validate_iso_date(exp_res, "Expiry date", errors)

        if exp_res and eff_date and exp_date and exp_date < eff_date:
            msg = "Expiry date precedes effective date."
            self._fail(exp_res, msg, confidence_cap=0.45)
            errors.append(msg)

        self._validate_non_negative_amount(by_name.get("contract_value"), "Contract value", errors)

        parties_res = by_name.get("parties_involved")
        if parties_res and isinstance(parties_res.structured_value, list):
            clean_parties = [str(p).strip() for p in parties_res.structured_value if str(p).strip()]
            if len(clean_parties) < 2:
                self._warn(
                    parties_res,
                    "Fewer than two contracting parties identified; please confirm parties involved.",
                    warnings=warnings,
                    confidence_cap=0.65,
                )

    def _validate_unknown(self, results: List[ExtractionResult], warnings: List[str], errors: List[str]) -> None:
        by_name = self._by_name(results)
        self._validate_common_contact_fields(by_name, warnings, errors)

    def validate(self, category: str, results: List[ExtractionResult]) -> ValidationReport:
        """Executes category-specific validation & reconciliation on merged results."""
        warnings: List[str] = []
        errors: List[str] = []
        cat = (category or "unknown").strip().lower()

        if cat == "invoice":
            self._validate_invoice(results, warnings, errors)
        elif cat == "receipt":
            self._validate_receipt(results, warnings, errors)
        elif cat == "bank_statement":
            self._validate_bank_statement(results, warnings, errors)
        elif cat == "identity_document":
            self._validate_identity_document(results, warnings, errors)
        elif cat == "academic_certificate":
            self._validate_academic_and_resume(results, warnings, errors, is_academic=True)
        elif cat == "resume":
            self._validate_academic_and_resume(results, warnings, errors, is_academic=False)
        elif cat == "legal_document":
            self._validate_legal_document(results, warnings, errors)
        else:
            self._validate_unknown(results, warnings, errors)

        return ValidationReport(results=results, warnings=warnings, errors=errors)


shared_validator = SharedDomainValidator()
