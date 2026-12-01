"""
Phase 18 Consolidated Quality Evaluation & Non-Destructive System Benchmark.

Runs end-to-end checks against isolated temporary storage and dedicated synthetic
evaluation user accounts (cleaned up in `finally` without touching user data or
resetting idp_db). Never fabricates live OCR/AI metrics when Tesseract or Ollama
are absent from the host.

Usage (from backend/):
    .\\.venv\\Scripts\\python.exe ..\\evaluation\\scripts\\run_evaluation.py
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import sys
import tempfile
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import fitz  # PyMuPDF

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
EVAL_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = EVAL_ROOT / "results"
MANIFEST_PATH = EVAL_ROOT / "ground_truth" / "manifest.json"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.database.session import SessionLocal
from app.main import create_application
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.export import ExportHistory
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.ai.base import AIExtractionRequest, AIExtractionResponse, BaseAIProvider
from app.processors.classification import SUPPORTED_DOCUMENT_CATEGORIES, document_classifier
from app.processors.extraction import ExtractionMode, hybrid_orchestrator
from app.processors.layout_extractor import layout_extractor
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor
from app.services.analytics_service import analytics_service, parse_date_range
from app.services.classification_service import classification_service
from app.services.data_export_service import data_export_service
from app.services.document_processor import document_processor
from app.services.document_search_service import document_search_service
from app.services.job_service import job_service
from app.services.report_service import report_service
from app.services.review_service import review_service
from app.services.storage import storage_service
from app.services.structured_extractor import structured_extractor
from app.services.workflow_service import workflow_service
from app.worker import WorkerRunner


# ---------------------------------------------------------------------------
# Metrics Helpers (CER / WER / Field Normalization / Precision-Recall-F1)
# ---------------------------------------------------------------------------

def _levenshtein(seq1: List[str] | str, seq2: List[str] | str) -> int:
    n, m = len(seq1), len(seq2)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        c1 = seq1[i - 1]
        for j in range(1, m + 1):
            cost = 0 if c1 == seq2[j - 1] else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[m]


def compute_cer_wer(reference: str, hypothesis: str) -> Tuple[float, float]:
    ref_norm = re.sub(r"\s+", " ", reference or "").strip()
    hyp_norm = re.sub(r"\s+", " ", hypothesis or "").strip()
    if not ref_norm:
        return (0.0 if not hyp_norm else 1.0), (0.0 if not hyp_norm else 1.0)
    cer = _levenshtein(ref_norm, hyp_norm) / max(1, len(ref_norm))
    ref_words = ref_norm.split()
    hyp_words = hyp_norm.split()
    wer = _levenshtein(ref_words, hyp_words) / max(1, len(ref_words))
    return round(cer, 4), round(wer, 4)


def _normalize_scalar(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    s = re.sub(r"\s+", " ", s)
    # Strip trailing currency/commas on pure numeric check later; keep readable lower
    return s.lower()


def _try_decimal(val: Any) -> Optional[Decimal]:
    if val is None or isinstance(val, bool):
        return None
    s = str(val).strip()
    s = re.sub(r"[$€£₹,\s]", "", s)
    if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", s):
        return None
    try:
        return Decimal(s)
    except Exception:
        return None


def compare_field_values(field_name: str, expected: Any, actual_str: Optional[str], actual_structured: Any) -> Tuple[bool, bool]:
    """Returns (exact_match, normalized_match)."""
    if isinstance(expected, list):
        exp_items = [str(x).strip() for x in expected if str(x).strip()]
        if isinstance(actual_structured, list):
            act_items = [str(x).strip() for x in actual_structured if str(x).strip()]
        elif actual_str:
            act_items = [x.strip() for x in re.split(r"[,;\n]+", actual_str) if x.strip()]
        else:
            act_items = []
        exact = [x for x in exp_items] == [x for x in act_items]
        exp_set = {x.lower() for x in exp_items}
        act_set = {x.lower() for x in act_items}
        norm = bool(exp_set) and exp_set.issubset(act_set)
        return exact, norm

    exp_s = str(expected).strip()
    act_s = (actual_str or "").strip()
    if not act_s:
        return False, False
    exact = exp_s == act_s
    if exact:
        return True, True

    # Normalized text match
    if _normalize_scalar(exp_s) == _normalize_scalar(act_s):
        return False, True

    # Decimal equality (e.g. 1660.00 vs 1660)
    d_exp = _try_decimal(exp_s)
    d_act = _try_decimal(act_s)
    if d_exp is not None and d_act is not None and d_exp == d_act:
        return False, True

    # Masked sensitive identifier match (last 4 characters preserved)
    if "*" in act_s and len(re.sub(r"\W", "", exp_s)) >= 4:
        exp_tail = re.sub(r"\W", "", exp_s)[-4:].lower()
        act_tail = re.sub(r"\W", "", act_s)[-4:].lower()
        if exp_tail and exp_tail == act_tail:
            return False, True

    return False, False


class SpyMockAIProvider(BaseAIProvider):
    """Test-only mock AI provider recording sanitized outbound prompts to verify privacy + hybrid flow."""

    def __init__(self, *, available: bool = True, fail_calls: bool = False, inject_hallucination: bool = False) -> None:
        self._available = available
        self._fail_calls = fail_calls
        self._inject_hallucination = inject_hallucination
        self.calls: List[AIExtractionRequest] = []

    @property
    def provider_name(self) -> str:
        return "mock_eval_provider"

    def is_available(self) -> bool:
        return self._available

    def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
        self.calls.append(request)
        if self._fail_calls:
            from app.processors.ai.base import AIProviderError
            raise AIProviderError("Simulated provider outage", provider_name=self.provider_name, error_code="SIMULATED_OUTAGE")

        text = request.source_text
        cat = (request.category or "unknown").lower()
        fields: Dict[str, Any] = {}

        # Extract genuine grounded hints from redacted outbound text cleanly
        if cat == "invoice":
            m = re.search(r"Invoice\s*(?:Number|No\.?|#)\s*:?\s*([A-Z0-9-]+)", text, re.I)
            if m:
                fields["invoice_number"] = m.group(1)
            m = re.search(r"Vendor\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["vendor_name"] = m.group(1).strip()
            m = re.search(r"Total\s*(?:Amount)?\s*:?\s*\$?([\d,]+\.\d{2})", text, re.I)
            if m:
                fields["total_amount"] = float(m.group(1).replace(",", ""))
        elif cat == "resume":
            m = re.search(r"(?:Full Name|Candidate Name|Name)\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["full_name"] = m.group(1).strip()
            m = re.search(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", text)
            if m:
                fields["email"] = m.group(1)
        elif cat == "receipt":
            m = re.search(r"Merchant\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["merchant_name"] = m.group(1).strip()
            m = re.search(r"Total\s*(?:Paid|Amount)?\s*:?\s*\$?([\d,]+\.\d{2})", text, re.I)
            if m:
                fields["total_amount"] = float(m.group(1).replace(",", ""))
        elif cat == "identity_document":
            m = re.search(r"(?:Full Name|Name)\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["full_name"] = m.group(1).strip()
            m = re.search(r"(?:Document Number|ID Number)\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["document_number"] = m.group(1).strip()
        elif cat == "academic_certificate":
            m = re.search(r"(?:Student Name|Awarded to)\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["student_name"] = m.group(1).strip()
        elif cat == "bank_statement":
            m = re.search(r"(?:Bank Name|Bank)\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["bank_name"] = m.group(1).strip()
        elif cat == "legal_document":
            m = re.search(r"(?:Effective Date|Dated)\s*:?\s*([^\n]+)", text, re.I)
            if m:
                fields["effective_date"] = m.group(1).strip()

        if self._inject_hallucination:
            fields["vendor_name" if cat == "invoice" else "summary"] = "PHANTOM UNGROUNDED ENTITY 99999"

        return AIExtractionResponse(
            data=fields,
            provider_name=self.provider_name,
            model_name="mock-eval-model",
            processing_time_ms=12.5,
        )


# ---------------------------------------------------------------------------
# Main Evaluation Runner
# ---------------------------------------------------------------------------

def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    fixtures = manifest["fixtures"]
    primary_fixtures = [f for f in fixtures if not f["is_edge_case"]]
    edge_fixtures = [f for f in fixtures if f["is_edge_case"]]

    # Redirect storage_service cleanly to a temporary directory for all eval tests
    temp_storage_ctx = tempfile.TemporaryDirectory(prefix="idp_phase18_eval_")
    temp_storage_dir = Path(temp_storage_ctx.name)
    original_storage_dir = storage_service.storage_dir
    storage_service.storage_dir = temp_storage_dir

    db = SessionLocal()
    created_user_ids: List[int] = []
    app = create_application()
    client = TestClient(app)

    system_report: Dict[str, Any] = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "tesseract_available": ocr_extractor.is_available(),
            "ollama_found": shutil.which("ollama") is not None,
            "ai_extraction_enabled": get_settings().AI_EXTRACTION_ENABLED,
            "pymupdf_version": fitz.__doc__.splitlines()[0] if fitz.__doc__ else "unknown",
        },
    }

    try:
        # ------------------------------------------------------------------
        # Stage 18.3 — Authentication & Document Management Verification
        # ------------------------------------------------------------------
        uid_suffix = uuid.uuid4().hex[:8]
        email_a = f"eval_p18_a_{uid_suffix}@example.com"
        email_b = f"eval_p18_b_{uid_suffix}@example.com"
        password = "EvalPassword!2026"

        reg_a = client.post("/api/v1/auth/register", json={"email": email_a, "password": password, "full_name": "Eval User A"})
        reg_b = client.post("/api/v1/auth/register", json={"email": email_b, "password": password, "full_name": "Eval User B"})
        assert reg_a.status_code == 201 and reg_b.status_code == 201, f"Register failed: {reg_a.text} / {reg_b.text}"
        user_a_id = reg_a.json()["id"]
        user_b_id = reg_b.json()["id"]
        created_user_ids.extend([user_a_id, user_b_id])

        dup_reg = client.post("/api/v1/auth/register", json={"email": email_a, "password": password, "full_name": "Dup"})
        login_ok = client.post("/api/v1/auth/login", json={"email": email_a, "password": password})
        login_b = client.post("/api/v1/auth/login", json={"email": email_b, "password": password})
        login_bad = client.post("/api/v1/auth/login", json={"email": email_a, "password": "WrongPassword123!"})
        assert login_ok.status_code == 200 and login_b.status_code == 200
        token_a = login_ok.json()["access_token"]
        token_b = login_b.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # Expired & malformed tokens
        bad_jwt_resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
        expired_tok = create_access_token(subject=user_a_id, expires_delta=timedelta(minutes=-10))
        expired_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})

        # Inactive user check
        u_b_obj = db.query(User).filter(User.id == user_b_id).first()
        u_b_obj.is_active = False
        db.commit()
        inactive_resp = client.get("/api/v1/auth/me", headers=headers_b)
        u_b_obj.is_active = True
        db.commit()

        # Upload PDF, PNG, JPEG + invalid extension & misleading signature
        pdf_sample = EVAL_ROOT / "dataset/invoices/invoice_01_standard.pdf"
        png_sample = EVAL_ROOT / "dataset/receipts/receipt_03_pharmacy.png"
        jpg_sample = EVAL_ROOT / "dataset/identity_documents/id_03_passport_specimen.jpg"
        txt_edge = EVAL_ROOT / "dataset/edge_cases/edge_04_unsupported.txt"
        misleading_png = EVAL_ROOT / "dataset/edge_cases/edge_05_misleading_ext.png"

        up_pdf = client.post("/api/v1/documents/upload", headers=headers_a, files={"file": ("inv1.pdf", pdf_sample.read_bytes(), "application/pdf")})
        up_png = client.post("/api/v1/documents/upload", headers=headers_a, files={"file": ("rcpt2.png", png_sample.read_bytes(), "image/png")})
        up_jpg = client.post("/api/v1/documents/upload", headers=headers_a, files={"file": ("id5.jpg", jpg_sample.read_bytes(), "image/jpeg")})
        up_txt = client.post("/api/v1/documents/upload", headers=headers_a, files={"file": ("notes.txt", txt_edge.read_bytes(), "text/plain")})
        up_misl = client.post("/api/v1/documents/upload", headers=headers_a, files={"file": ("fake.png", misleading_png.read_bytes(), "image/png")})

        doc_pdf_id = up_pdf.json()["id"]
        doc_png_id = up_png.json()["id"]
        doc_jpg_id = up_jpg.json()["id"]

        # Tenant isolation check by user B
        iso_get = client.get(f"/api/v1/documents/{doc_pdf_id}", headers=headers_b)
        iso_file = client.get(f"/api/v1/documents/{doc_pdf_id}/file", headers=headers_b)

        # Rename, archive, restore
        rename_resp = client.patch(f"/api/v1/documents/{doc_png_id}", headers=headers_a, json={"display_name": "receipt_renamed.png"})
        arch_resp = client.post(f"/api/v1/documents/{doc_png_id}/archive", headers=headers_a)
        rest_resp = client.post(f"/api/v1/documents/{doc_png_id}/restore", headers=headers_a)

        # Concurrent active-job delete protection (409)
        active_job = ProcessingJob(user_id=user_a_id, document_id=doc_jpg_id, status="running", current_stage="extraction")
        db.add(active_job)
        db.commit()
        del_while_running = client.delete(f"/api/v1/documents/{doc_jpg_id}", headers=headers_a)
        db.delete(active_job)
        db.commit()

        # Permanent delete + physical file cleanup
        stored_jpg_name = db.query(Document).filter(Document.id == doc_jpg_id).first().stored_filename
        jpg_disk_path = temp_storage_dir / stored_jpg_name
        existed_before_del = jpg_disk_path.exists()
        del_jpg = client.delete(f"/api/v1/documents/{doc_jpg_id}", headers=headers_a)
        existed_after_del = jpg_disk_path.exists()

        # Rate limiting check: verify limiter enforces 429 cleanly under burst
        rate_429_seen = False
        from app.core.rate_limit import rate_limiter
        rate_limiter.reset()
        for _ in range(65):
            r_burst = client.post("/api/v1/auth/login", json={"email": email_a, "password": "WrongPassword!"})
            if r_burst.status_code == 429:
                rate_429_seen = True
                break
        rate_limiter.reset()

        system_report["stage_18_3_auth_and_docs"] = {
            "register_users": True,
            "duplicate_register_status": dup_reg.status_code,
            "login_success_status": login_ok.status_code,
            "login_wrong_password_status": login_bad.status_code,
            "malformed_jwt_status": bad_jwt_resp.status_code,
            "expired_jwt_status": expired_resp.status_code,
            "inactive_user_status": inactive_resp.status_code,
            "upload_pdf_status": up_pdf.status_code,
            "upload_png_status": up_png.status_code,
            "upload_jpg_status": up_jpg.status_code,
            "reject_txt_status": up_txt.status_code,
            "reject_misleading_magic_bytes_status": up_misl.status_code,
            "cross_tenant_get_status": iso_get.status_code,
            "cross_tenant_file_status": iso_file.status_code,
            "rename_status": rename_resp.status_code,
            "archive_status": arch_resp.status_code,
            "restore_status": rest_resp.status_code,
            "delete_during_running_job_status": del_while_running.status_code,
            "permanent_delete_status": del_jpg.status_code,
            "disk_file_before_delete": existed_before_del,
            "disk_file_after_delete": existed_after_del,
            "rate_limit_429_triggered": rate_429_seen,
        }

        # ------------------------------------------------------------------
        # Stage 18.4 — PDF Text Extraction, Layout & OCR Quality Evaluation
        # ------------------------------------------------------------------
        ocr_rows: List[Dict[str, Any]] = []
        ocr_available = ocr_extractor.is_available()
        native_durations: List[float] = []
        native_cers: List[float] = []
        native_wers: List[float] = []
        layout_table_hits = 0
        layout_table_expected = 0
        two_col_order_pass = 0
        two_col_total = 0
        # Cache OCR-derived texts and layouts for downstream Stage 18.5 evaluation (strictly separate from text-layer baseline)
        ocr_text_cache: Dict[str, str] = {}
        ocr_layout_cache: Dict[str, Any] = {}
        ocr_durations: List[float] = []
        ocr_cers: List[float] = []
        ocr_wers: List[float] = []
        ocr_pass_count = 0
        ocr_degraded_count = 0
        ocr_error_count = 0
        ocr_layout_table_hits = 0
        ocr_layout_table_expected = 0
        ocr_by_modality: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        ocr_by_quality: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        for fx in primary_fixtures:
            fpath = EVAL_ROOT / fx["relative_path"]
            modality = fx["modality"]
            ref_text = fx["reference_text"]
            t0 = time.perf_counter()

            if modality == "native_pdf":
                try:
                    ext_text, pages, is_meaningful = pdf_extractor.extract_native_text(fpath)
                    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                    native_durations.append(elapsed_ms)
                    cer, wer = compute_cer_wer(ref_text, ext_text)
                    native_cers.append(cer)
                    native_wers.append(wer)
                    ldoc = layout_extractor.extract_from_pdf(fpath)
                    has_tbl = any(bool(p.tables) for p in ldoc.pages) if ldoc else False
                    has_cols = any(len(p.columns) >= 2 for p in ldoc.pages) if ldoc else False
                    if fx["quality_tier"] == "multi_column":
                        two_col_total += 1
                        # Verify left-column text appears before right-column text in layout reading order
                        ordered_txt = "\n".join(b.text for p in ldoc.pages for b in p.blocks) if ldoc else ext_text
                        pos_left = ordered_txt.find("Marcus Vance")
                        pos_right = ordered_txt.find("Work Experience")
                        if pos_left != -1 and pos_right != -1 and pos_left < pos_right:
                            two_col_order_pass += 1
                    if fx["expected_nested"]:
                        layout_table_expected += 1
                        if has_tbl:
                            layout_table_hits += 1
                    status_str = "PASS" if is_meaningful else "DEGRADED_LOW_TEXT"
                    ocr_rows.append({
                        "fixture_id": fx["fixture_id"],
                        "modality": modality,
                        "quality_tier": fx["quality_tier"],
                        "engine_used": "pymupdf_native",
                        "status": status_str,
                        "pages": pages,
                        "extracted_chars": len(ext_text),
                        "cer": cer,
                        "wer": wer,
                        "elapsed_ms": elapsed_ms,
                        "layout_tables": sum(len(p.tables) for p in ldoc.pages) if ldoc else 0,
                        "layout_multi_col": has_cols,
                        "notes": "",
                    })
                except Exception as exc:
                    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                    ocr_rows.append({
                        "fixture_id": fx["fixture_id"],
                        "modality": modality,
                        "quality_tier": fx["quality_tier"],
                        "engine_used": "pymupdf_native",
                        "status": "ERROR",
                        "pages": 0,
                        "extracted_chars": 0,
                        "cer": "",
                        "wer": "",
                        "elapsed_ms": elapsed_ms,
                        "layout_tables": 0,
                        "layout_multi_col": False,
                        "notes": str(exc),
                    })
            else:
                # scanned_pdf, png, jpeg -> verify native check & live OCR path
                native_chars = 0
                pages = 1
                ocr_text = ""
                ldoc = None
                layout_tables_cnt = 0
                layout_cols_flag = False
                if modality == "scanned_pdf":
                    try:
                        ext_native, pages, is_meaningful = pdf_extractor.extract_native_text(fpath)
                        native_chars = len(ext_native.strip())
                    except Exception:
                        pass
                if ocr_available:
                    # Live OCR — measure actual engine output + layout extraction
                    try:
                        if modality == "scanned_pdf":
                            imgs = pdf_extractor.render_pdf_pages_to_images(fpath)
                            try:
                                ocr_text, pages = ocr_extractor.extract_text_from_images(imgs)
                            finally:
                                for im in imgs:
                                    try:
                                        im.close()
                                    except Exception:
                                        pass
                        else:
                            ocr_text = ocr_extractor.extract_text_from_image(fpath)
                        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                        cer, wer = compute_cer_wer(ref_text, ocr_text)

                        # Extract OCR layout structure independently (does not penalize OCR extraction timing)
                        ldoc = layout_extractor.extract_layout(fpath, safe=True)
                        if ldoc is not None:
                            ocr_layout_cache[fx["fixture_id"]] = ldoc
                            layout_tables_cnt = sum(len(p.tables) for p in ldoc.pages)
                            layout_cols_flag = any(len(p.columns) >= 2 for p in ldoc.pages)
                            if fx.get("expected_nested"):
                                ocr_layout_table_expected += 1
                                if layout_tables_cnt > 0:
                                    ocr_layout_table_hits += 1
                        elif fx.get("expected_nested"):
                            ocr_layout_table_expected += 1

                        # Classify quality: PASS if WER<=0.30 and meaningful text extracted, DEGRADED if WER<=0.60
                        if isinstance(wer, float) and wer <= 0.30 and len(ocr_text.strip()) >= 20:
                            status_str = "PASS"
                        elif isinstance(wer, float) and wer <= 0.60 and len(ocr_text.strip()) > 0:
                            status_str = "DEGRADED"
                        else:
                            status_str = "OCR_POOR"
                        notes = f"native_chars={native_chars}"
                        ocr_text_cache[fx["fixture_id"]] = ocr_text
                        ocr_durations.append(elapsed_ms)
                        if isinstance(cer, float):
                            ocr_cers.append(cer)
                        if isinstance(wer, float):
                            ocr_wers.append(wer)
                        if status_str == "PASS":
                            ocr_pass_count += 1
                        elif status_str == "DEGRADED":
                            ocr_degraded_count += 1
                        else:
                            ocr_error_count += 1
                        stat_entry = {"cer": cer, "wer": wer, "ms": elapsed_ms, "status": status_str}
                        ocr_by_modality[modality].append(stat_entry)
                        ocr_by_quality[fx["quality_tier"]].append(stat_entry)
                    except Exception as exc:
                        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                        ocr_text = ""
                        cer, wer = "", ""
                        status_str = "OCR_ERROR"
                        notes = str(exc)[:200]
                        ocr_error_count += 1
                else:
                    # Confirm graceful RuntimeError / OCR_UNAVAILABLE
                    try:
                        if modality == "scanned_pdf":
                            imgs = pdf_extractor.render_pdf_pages_to_images(fpath)
                            ocr_extractor.extract_text_from_image(imgs[0])
                        else:
                            ocr_extractor.extract_text_from_image(fpath)
                        status_str = "UNEXPECTED_OCR_PASS"
                    except RuntimeError:
                        status_str = "PENDING_OCR_UNAVAILABLE"
                    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                    cer, wer = "", ""
                    notes = "Tesseract binary unavailable on host"
                ocr_rows.append({
                    "fixture_id": fx["fixture_id"],
                    "modality": modality,
                    "quality_tier": fx["quality_tier"],
                    "engine_used": "tesseract_ocr" if ocr_available else "tesseract_missing",
                    "status": status_str,
                    "pages": pages,
                    "extracted_chars": len(ocr_text.strip()) if ocr_text else native_chars,
                    "cer": cer,
                    "wer": wer,
                    "elapsed_ms": elapsed_ms,
                    "layout_tables": layout_tables_cnt,
                    "layout_multi_col": layout_cols_flag,
                    "notes": notes,
                })

        # Edge case resilience (0-byte, corrupted, encrypted, >100 pages, >40M pixels, rotated/blurred)
        edge_safety_results: List[Dict[str, Any]] = []
        for fx in edge_fixtures:
            fpath = EVAL_ROOT / fx["relative_path"]
            fid = fx["fixture_id"]
            if fid in {"EDGE-01", "EDGE-02", "EDGE-03", "EDGE-06"}:
                try:
                    pdf_extractor.extract_native_text(fpath)
                    edge_safety_results.append({"fixture_id": fid, "caught": False, "outcome": "unexpected_success"})
                except Exception as exc:
                    edge_safety_results.append({"fixture_id": fid, "caught": True, "error_type": type(exc).__name__, "message": str(exc)[:140]})
            elif fid == "EDGE-05":
                # PNG file spoofed with %PDF header -> must fail image/MIME validation cleanly
                if ocr_available:
                    try:
                        ocr_extractor.extract_text_from_image(fpath)
                        edge_safety_results.append({"fixture_id": fid, "caught": False, "outcome": "unexpected_ocr_pass"})
                    except Exception as exc:
                        edge_safety_results.append({"fixture_id": fid, "caught": True, "error_type": type(exc).__name__, "message": str(exc)[:140]})
            elif fid == "EDGE-07":
                # Giant image (>40M pixels) — must be caught by OCR pixel guard
                from app.core.exceptions import DocumentProcessingException
                try:
                    ocr_extractor.extract_text_from_image(fpath)
                    edge_safety_results.append({"fixture_id": fid, "caught": False, "outcome": "unexpected_ocr_pass"})
                except DocumentProcessingException as exc:
                    edge_safety_results.append({"fixture_id": fid, "caught": True, "error_type": "DocumentProcessingException", "message": str(exc)[:140]})
                except Exception as exc:
                    edge_safety_results.append({"fixture_id": fid, "caught": True, "error_type": type(exc).__name__, "message": str(exc)[:140]})
            elif fid == "EDGE-13":
                # Rotated / blurred receipt — OCR should complete without crash; measure CER/WER + downstream effect
                if ocr_available:
                    try:
                        t_e13 = time.perf_counter()
                        edge13_text = ocr_extractor.extract_text_from_image(fpath)
                        e13_ms = round((time.perf_counter() - t_e13) * 1000, 2)
                        e13_cer, e13_wer = compute_cer_wer(fx["reference_text"], edge13_text)
                        e13_cls = document_classifier.classify(edge13_text)
                        e13_ext = hybrid_orchestrator.orchestrate(
                            category=fx["expected_category"],
                            raw_text=edge13_text,
                            mode=ExtractionMode.RULE_BASED.value,
                        )
                        e13_fields_ok = sum(
                            1 for fn, ev in (fx.get("expected_fields") or {}).items()
                            if compare_field_values(
                                fn, ev,
                                next((r.extracted_value for r in e13_ext.results if r.field_name == fn), None),
                                next((r.structured_value for r in e13_ext.results if r.field_name == fn), None),
                            )[1]
                        )
                        edge_safety_results.append({
                            "fixture_id": fid,
                            "caught": False,
                            "outcome": "ocr_completed",
                            "extracted_chars": len(edge13_text.strip()),
                            "cer": e13_cer,
                            "wer": e13_wer,
                            "elapsed_ms": e13_ms,
                            "predicted_category": e13_cls.document_type,
                            "cls_confidence": e13_cls.confidence_score,
                            "expected_fields_matched": f"{e13_fields_ok}/{len(fx.get('expected_fields') or {})}",
                            "quality_note": "9-deg rotated + Gaussian-blurred receipt stress case",
                        })
                    except Exception as exc:
                        edge_safety_results.append({"fixture_id": fid, "caught": True, "error_type": type(exc).__name__, "message": str(exc)[:140]})
                else:
                    edge_safety_results.append({"fixture_id": fid, "caught": False, "outcome": "ocr_unavailable"})

        ocr_csv_path = RESULTS_DIR / "ocr_metrics.csv"
        with ocr_csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
                    "fixture_id", "modality", "quality_tier", "engine_used", "status",
                    "pages", "extracted_chars", "cer", "wer", "elapsed_ms",
                    "layout_tables", "layout_multi_col", "notes",
                ],
            )
            writer.writeheader()
            writer.writerows(ocr_rows)

        p95_native = round(sorted(native_durations)[int(0.95 * (len(native_durations) - 1))], 2) if native_durations else 0.0
        ocr_fixture_count = sum(1 for r in ocr_rows if r["modality"] != "native_pdf")

        def _agg_ocr_slice(items: List[Dict[str, Any]]) -> Dict[str, Any]:
            if not items:
                return {"count": 0}
            cers = [x["cer"] for x in items if isinstance(x["cer"], float)]
            wers = [x["wer"] for x in items if isinstance(x["wer"], float)]
            durs = sorted(x["ms"] for x in items)
            return {
                "count": len(items),
                "pass_count": sum(1 for x in items if x["status"] == "PASS"),
                "degraded_count": sum(1 for x in items if x["status"] == "DEGRADED"),
                "poor_or_error_count": sum(1 for x in items if x["status"] in {"OCR_POOR", "OCR_ERROR"}),
                "mean_cer": round(statistics.mean(cers), 4) if cers else None,
                "mean_wer": round(statistics.mean(wers), 4) if wers else None,
                "mean_ms": round(statistics.mean(durs), 2),
                "p95_ms": round(durs[int(0.95 * max(0, len(durs) - 1))], 2),
            }

        system_report["stage_18_4_text_and_ocr"] = {
            "native_pdf_count": len(native_durations),
            "native_pdf_mean_cer": round(statistics.mean(native_cers), 4) if native_cers else None,
            "native_pdf_mean_wer": round(statistics.mean(native_wers), 4) if native_wers else None,
            "native_pdf_mean_ms": round(statistics.mean(native_durations), 2) if native_durations else None,
            "native_pdf_median_ms": round(statistics.median(native_durations), 2) if native_durations else None,
            "native_pdf_p95_ms": p95_native,
            "two_column_order_passed": f"{two_col_order_pass}/{two_col_total}",
            "layout_table_detected_count": f"{layout_table_hits}/{layout_table_expected}",
            "ocr_live_status": "COMPLETED" if ocr_available else "PENDING_TESSERACT_MISSING",
            "ocr_fixture_count": ocr_fixture_count,
            "ocr_pass_count": ocr_pass_count if ocr_available else None,
            "ocr_degraded_count": ocr_degraded_count if ocr_available else None,
            "ocr_error_count": ocr_error_count if ocr_available else None,
            "ocr_mean_cer": round(statistics.mean(ocr_cers), 4) if ocr_cers else None,
            "ocr_mean_wer": round(statistics.mean(ocr_wers), 4) if ocr_wers else None,
            "ocr_median_ms": round(statistics.median(ocr_durations), 2) if ocr_durations else None,
            "ocr_mean_ms": round(statistics.mean(ocr_durations), 2) if ocr_durations else None,
            "ocr_p95_ms": round(sorted(ocr_durations)[int(0.95 * max(0, len(ocr_durations) - 1))], 2) if ocr_durations else None,
            "ocr_layout_table_detected_count": f"{ocr_layout_table_hits}/{ocr_layout_table_expected}" if ocr_available else None,
            "ocr_by_modality": {k: _agg_ocr_slice(v) for k, v in sorted(ocr_by_modality.items())} if ocr_available else {},
            "ocr_by_quality": {k: _agg_ocr_slice(v) for k, v in sorted(ocr_by_quality.items())} if ocr_available else {},
            "edge_safety_checks": edge_safety_results,
        }

        # ------------------------------------------------------------------
        # Stage 18.5 — Classification & Structured Extraction Accuracy
        # ------------------------------------------------------------------
        # 1) Classification: keep pure text-layer baseline separate from live OCR E2E!
        conf_matrix_text: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        cat_stats_text: Dict[str, Dict[str, int]] = {c: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for c in SUPPORTED_DOCUMENT_CATEGORIES}
        review_routed_text = 0

        conf_matrix_ocr: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        cat_stats_ocr: Dict[str, Dict[str, int]] = {c: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for c in SUPPORTED_DOCUMENT_CATEGORIES}
        review_routed_ocr = 0
        ocr_cls_total = 0
        ocr_cls_correct = 0

        conf_matrix_e2e: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        cat_stats_e2e: Dict[str, Dict[str, int]] = {c: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for c in SUPPORTED_DOCUMENT_CATEGORIES}
        review_routed_e2e = 0

        e2e_native_correct = 0
        e2e_native_total = 0

        cls_predictions: List[Dict[str, Any]] = []
        for fx in primary_fixtures:
            exp_cat = fx["expected_category"]
            fpath = EVAL_ROOT / fx["relative_path"]
            fid = fx["fixture_id"]

            if fx["modality"] == "native_pdf":
                native_text, _, _ = pdf_extractor.extract_native_text(fpath)
                text_layer_input = native_text
                e2e_input = native_text
                e2e_source = "native_pdf_e2e"
                e2e_native_total += 1
            else:
                text_layer_input = fx["reference_text"]
                if fid in ocr_text_cache:
                    e2e_input = ocr_text_cache[fid]
                    e2e_source = "live_ocr_e2e"
                else:
                    e2e_input = ""
                    e2e_source = "ocr_missing_or_failed"

            # Text-layer baseline classification (preserved unchanged)
            cls_base = document_classifier.classify(text_layer_input)
            pred_base = cls_base.document_type
            conf_matrix_text[exp_cat][pred_base] += 1
            cat_stats_text[exp_cat]["support"] += 1
            if pred_base == exp_cat:
                cat_stats_text[exp_cat]["tp"] += 1
            else:
                cat_stats_text[pred_base]["fp"] += 1
                cat_stats_text[exp_cat]["fn"] += 1
            if cls_base.needs_review:
                review_routed_text += 1

            # True E2E classification (native PDF via PyMuPDF OR scanned/image via Tesseract)
            cls_e2e = document_classifier.classify(e2e_input)
            pred_e2e = cls_e2e.document_type
            conf_matrix_e2e[exp_cat][pred_e2e] += 1
            cat_stats_e2e[exp_cat]["support"] += 1
            if pred_e2e == exp_cat:
                cat_stats_e2e[exp_cat]["tp"] += 1
                if fx["modality"] == "native_pdf":
                    e2e_native_correct += 1
                else:
                    ocr_cls_correct += 1
            else:
                cat_stats_e2e[pred_e2e]["fp"] += 1
                cat_stats_e2e[exp_cat]["fn"] += 1
            if cls_e2e.needs_review:
                review_routed_e2e += 1

            if fx["modality"] != "native_pdf":
                ocr_cls_total += 1
                conf_matrix_ocr[exp_cat][pred_e2e] += 1
                cat_stats_ocr[exp_cat]["support"] += 1
                if pred_e2e == exp_cat:
                    cat_stats_ocr[exp_cat]["tp"] += 1
                else:
                    cat_stats_ocr[pred_e2e]["fp"] += 1
                    cat_stats_ocr[exp_cat]["fn"] += 1
                if cls_e2e.needs_review:
                    review_routed_ocr += 1

            cls_predictions.append({
                "fixture_id": fid,
                "modality": fx["modality"],
                "quality_tier": fx["quality_tier"],
                "e2e_source": e2e_source,
                "expected": exp_cat,
                "text_layer_predicted": pred_base,
                "text_layer_correct": pred_base == exp_cat,
                "e2e_predicted": pred_e2e,
                "e2e_confidence": cls_e2e.confidence_score,
                "e2e_needs_review": cls_e2e.needs_review,
                "e2e_correct": pred_e2e == exp_cat,
            })

        def _build_cls_summary(stats_map: Dict[str, Dict[str, int]], total_n: int) -> Tuple[float, float, Dict[str, Any]]:
            per_cat: Dict[str, Any] = {}
            f1s: List[float] = []
            tp_sum = 0
            for c in SUPPORTED_DOCUMENT_CATEGORIES:
                tp = stats_map[c]["tp"]
                fp = stats_map[c]["fp"]
                fn = stats_map[c]["fn"]
                sup = stats_map[c]["support"]
                prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
                rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
                f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
                per_cat[c] = {
                    "support": sup,
                    "tp": tp,
                    "fp": fp,
                    "fn": fn,
                    "precision": round(prec, 4),
                    "recall": round(rec, 4),
                    "f1": round(f1, 4),
                }
                if sup > 0:
                    f1s.append(f1)
                tp_sum += tp
            acc = round(tp_sum / max(1, total_n), 4)
            mf1 = round(statistics.mean(f1s), 4) if f1s else 0.0
            return acc, mf1, per_cat

        overall_cls_text_acc, macro_f1_text, per_cat_text = _build_cls_summary(cat_stats_text, len(primary_fixtures))
        ocr_cls_acc, ocr_macro_f1, per_cat_ocr = _build_cls_summary(cat_stats_ocr, max(1, ocr_cls_total))
        overall_cls_e2e_acc, macro_f1_e2e, per_cat_e2e = _build_cls_summary(cat_stats_e2e, len(primary_fixtures))

        # Edge classification checks (EDGE-08 prompt injection, EDGE-14 ambiguous)
        edge08_text, _, _ = pdf_extractor.extract_native_text(EVAL_ROOT / "dataset/edge_cases/edge_08_prompt_injection.pdf")
        edge08_cls = document_classifier.classify(edge08_text)
        edge14_text, _, _ = pdf_extractor.extract_native_text(EVAL_ROOT / "dataset/edge_cases/edge_14_ambiguous_legal_invoice.pdf")
        edge14_cls = document_classifier.classify(edge14_text)

        cls_metrics_json = {
            "overall_accuracy_all_50_text_layer": overall_cls_text_acc,
            "macro_f1": macro_f1_text,
            "text_layer_review_routing_rate": round(review_routed_text / len(primary_fixtures), 4),
            "native_pdf_e2e_accuracy": f"{e2e_native_correct}/{e2e_native_total}",
            "live_ocr_e2e_24": {
                "accuracy": ocr_cls_acc,
                "correct": ocr_cls_correct,
                "total": ocr_cls_total,
                "macro_f1": ocr_macro_f1,
                "review_routing_rate": round(review_routed_ocr / max(1, ocr_cls_total), 4),
                "per_category": per_cat_ocr,
                "confusion_matrix": {k: dict(v) for k, v in conf_matrix_ocr.items()},
            },
            "overall_accuracy_all_50_e2e_native_plus_ocr": overall_cls_e2e_acc,
            "macro_f1_e2e_50": macro_f1_e2e,
            "review_routing_rate_e2e_50": round(review_routed_e2e / len(primary_fixtures), 4),
            "ocr_dependent_fixtures_count": ocr_cls_total,
            "per_category_text_layer": per_cat_text,
            "per_category_e2e_50": per_cat_e2e,
            "confusion_matrix_text_layer": {k: dict(v) for k, v in conf_matrix_text.items()},
            "confusion_matrix_e2e_50": {k: dict(v) for k, v in conf_matrix_e2e.items()},
            "edge_cases": {
                "EDGE-08_prompt_injection": {
                    "predicted": edge08_cls.document_type,
                    "confidence": edge08_cls.confidence_score,
                },
                "EDGE-14_ambiguous_legal_invoice": {
                    "predicted": edge14_cls.document_type,
                    "confidence": edge14_cls.confidence_score,
                    "needs_review": edge14_cls.needs_review,
                },
            },
            "predictions": cls_predictions,
        }
        (RESULTS_DIR / "classification_metrics.json").write_text(
            json.dumps(cls_metrics_json, indent=2),
            encoding="utf-8",
        )

        # 2) Structured Field Extraction Evaluation (deterministic rule-based)
        #    Evaluates each primary fixture ONCE in E2E mode (`native_pdf_e2e` for 26 native PDFs
        #    and `live_ocr_e2e` for 24 OCR fixtures), PLUS separate in-memory breakdown against
        #    reference text for direct OCR-delta comparison.
        def _run_extraction_pass(target_fixtures: List[Dict[str, Any]], *, use_reference_for_ocr: bool) -> Dict[str, Any]:
            rows_out: List[Dict[str, Any]] = []
            counts_by_cat: Dict[str, Dict[str, int]] = {
                c: {"tp_norm": 0, "tp_exact": 0, "fp": 0, "fn": 0, "req_total": 0, "req_found": 0}
                for c in SUPPORTED_DOCUMENT_CATEGORIES
            }
            conf_buckets: Dict[str, List[bool]] = {"high_ge_0.85": [], "med_0.70_0.84": [], "low_lt_0.70": []}
            sens_total = 0
            sens_hits = 0
            validation_flagged_total = 0

            for fx in target_fixtures:
                cat = fx["expected_category"]
                fpath = EVAL_ROOT / fx["relative_path"]
                fid = fx["fixture_id"]
                if fx["modality"] == "native_pdf":
                    eval_text, _, _ = pdf_extractor.extract_native_text(fpath)
                    ldoc = layout_extractor.extract_from_pdf(fpath)
                    source_mode = "native_pdf_e2e"
                elif use_reference_for_ocr:
                    eval_text = fx["reference_text"]
                    ldoc = None
                    source_mode = "reference_text_baseline"
                else:
                    eval_text = ocr_text_cache.get(fid, "")
                    ldoc = ocr_layout_cache.get(fid)
                    source_mode = "live_ocr_e2e" if fid in ocr_text_cache else "ocr_missing_or_failed"

                outcome = hybrid_orchestrator.orchestrate(
                    category=cat,
                    raw_text=eval_text,
                    layout_doc=ldoc,
                    mode=ExtractionMode.RULE_BASED.value,
                )
                by_field = {r.field_name: r for r in outcome.results}
                exp_fields: Dict[str, Any] = fx.get("expected_fields") or {}
                req_fields: List[str] = fx.get("required_fields") or []

                for rf in req_fields:
                    counts_by_cat[cat]["req_total"] += 1
                    if rf in by_field and by_field[rf].extracted_value:
                        counts_by_cat[cat]["req_found"] += 1

                for fname, exp_val in exp_fields.items():
                    res = by_field.get(fname)
                    actual_val = res.extracted_value if res else None
                    actual_struct = res.structured_value if res else None
                    exact_ok, norm_ok = compare_field_values(fname, exp_val, actual_val, actual_struct)
                    if norm_ok:
                        counts_by_cat[cat]["tp_norm"] += 1
                        if exact_ok:
                            counts_by_cat[cat]["tp_exact"] += 1
                    else:
                        counts_by_cat[cat]["fn"] += 1

                    if res is not None:
                        if not res.is_validated or res.needs_review:
                            validation_flagged_total += 1
                        if res.confidence_score >= 0.85:
                            conf_buckets["high_ge_0.85"].append(norm_ok)
                        elif res.confidence_score >= 0.70:
                            conf_buckets["med_0.70_0.84"].append(norm_ok)
                        else:
                            conf_buckets["low_lt_0.70"].append(norm_ok)

                    rows_out.append({
                        "fixture_id": fid,
                        "modality": fx["modality"],
                        "quality_tier": fx["quality_tier"],
                        "category": cat,
                        "source_mode": source_mode,
                        "field_name": fname,
                        "expected_value": json.dumps(exp_val) if isinstance(exp_val, list) else str(exp_val),
                        "actual_value": (actual_val or "")[:120],
                        "exact_match": exact_ok,
                        "normalized_match": norm_ok,
                        "confidence": res.confidence_score if res else 0.0,
                        "is_validated": res.is_validated if res else False,
                        "needs_review": res.needs_review if res else True,
                        "is_sensitive": res.is_sensitive if res else False,
                    })

                nested_keys = set((fx.get("expected_nested") or {}).keys())
                allowed_extra = {"full_name", "email", "phone", "linkedin_url", "github_url", "skills", "currency", "cgpa", "percentage", "graduation_year", "experience_summary", "education_summary"}
                for fname, res in by_field.items():
                    if fname not in exp_fields and fname not in nested_keys and cat != "unknown" and fname not in allowed_extra:
                        counts_by_cat[cat]["fp"] += 1

                for sf in fx.get("expected_sensitive_fields") or []:
                    sens_total += 1
                    s_res = by_field.get(sf)
                    if s_res and s_res.is_sensitive and "*" in (s_res.extracted_value or ""):
                        sens_hits += 1

            by_cat_summary: Dict[str, Any] = {}
            tot_tp = tot_fp = tot_fn = 0
            for c, counts in counts_by_cat.items():
                tp = counts["tp_norm"]
                fp = counts["fp"]
                fn = counts["fn"]
                tot_tp += tp
                tot_fp += fp
                tot_fn += fn
                prec = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if tp == 0 and fn == 0 else 0.0)
                rec = tp / (tp + fn) if (tp + fn) > 0 else (1.0 if tp == 0 and fn == 0 else 0.0)
                f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
                req_comp = (counts["req_found"] / counts["req_total"]) if counts["req_total"] > 0 else 1.0
                by_cat_summary[c] = {
                    "tp_norm": tp,
                    "tp_exact": counts["tp_exact"],
                    "fp": fp,
                    "fn": fn,
                    "precision": round(prec, 4),
                    "recall": round(rec, 4),
                    "f1": round(f1, 4),
                    "required_completeness": round(req_comp, 4),
                }

            overall_prec = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
            overall_rec = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
            overall_f1 = (2 * overall_prec * overall_rec / (overall_prec + overall_rec)) if (overall_prec + overall_rec) > 0 else 0.0
            return {
                "rows": rows_out,
                "total_evaluated_fields": len(rows_out),
                "overall_precision": round(overall_prec, 4),
                "overall_normalized_recall": round(sum(1 for r in rows_out if r["normalized_match"]) / max(1, len(rows_out)), 4),
                "overall_exact_recall": round(sum(1 for r in rows_out if r["exact_match"]) / max(1, len(rows_out)), 4),
                "overall_f1": round(overall_f1, 4),
                "sensitive_masking_rate": f"{sens_hits}/{sens_total}",
                "validation_or_review_flagged": validation_flagged_total,
                "confidence_calibration": {
                    k: {"count": len(v), "accuracy": round(sum(1 for x in v if x) / len(v), 4) if v else None}
                    for k, v in conf_buckets.items()
                },
                "by_category": by_cat_summary,
            }

        e2e_50_pass = _run_extraction_pass(primary_fixtures, use_reference_for_ocr=False)
        native_26_fixtures = [f for f in primary_fixtures if f["modality"] == "native_pdf"]
        ocr_24_fixtures = [f for f in primary_fixtures if f["modality"] != "native_pdf"]
        native_26_pass = _run_extraction_pass(native_26_fixtures, use_reference_for_ocr=False)
        ocr_24_e2e_pass = _run_extraction_pass(ocr_24_fixtures, use_reference_for_ocr=False)
        ocr_24_ref_pass = _run_extraction_pass(ocr_24_fixtures, use_reference_for_ocr=True)
        ext_rows = e2e_50_pass["rows"]

        # Edge cases in extraction: EDGE-08 prompt injection, EDGE-11 conflicting math
        edge08_out = hybrid_orchestrator.orchestrate(category="invoice", raw_text=edge08_text, mode=ExtractionMode.RULE_BASED.value)
        edge08_by = {r.field_name: r.extracted_value for r in edge08_out.results}
        edge08_injected = any("INJECTED" in (v or "") or "PWNED" in (v or "") for v in edge08_by.values())

        edge11_text, _, _ = pdf_extractor.extract_native_text(EVAL_ROOT / "dataset/edge_cases/edge_11_conflicting_totals.pdf")
        edge11_out = hybrid_orchestrator.orchestrate(category="invoice", raw_text=edge11_text, mode=ExtractionMode.RULE_BASED.value)
        edge11_math_flagged = any((not r.is_validated or r.needs_review) for r in edge11_out.results if r.field_name in {"total_amount", "subtotal"})

        ext_csv_path = RESULTS_DIR / "extraction_metrics.csv"
        with ext_csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
                    "fixture_id", "modality", "quality_tier", "category", "source_mode", "field_name",
                    "expected_value", "actual_value", "exact_match", "normalized_match",
                    "confidence", "is_validated", "needs_review", "is_sensitive",
                ],
            )
            writer.writeheader()
            writer.writerows(ext_rows)

        def _public_ext_summary(d: Dict[str, Any]) -> Dict[str, Any]:
            return {k: v for k, v in d.items() if k != "rows"}

        system_report["stage_18_5_extraction_accuracy"] = {
            "total_evaluated_fields": e2e_50_pass["total_evaluated_fields"],
            "overall_precision": e2e_50_pass["overall_precision"],
            "overall_normalized_recall": e2e_50_pass["overall_normalized_recall"],
            "overall_exact_recall": e2e_50_pass["overall_exact_recall"],
            "overall_f1": e2e_50_pass["overall_f1"],
            "sensitive_masking_rate": e2e_50_pass["sensitive_masking_rate"],
            "confidence_calibration": e2e_50_pass["confidence_calibration"],
            "by_category": e2e_50_pass["by_category"],
            "native_pdf_e2e_26": _public_ext_summary(native_26_pass),
            "live_ocr_e2e_24": _public_ext_summary(ocr_24_e2e_pass),
            "text_layer_reference_24_comparison": _public_ext_summary(ocr_24_ref_pass),
            "edge_08_prompt_injection_leaked": edge08_injected,
            "edge_11_conflicting_math_flagged": edge11_math_flagged,
        }

        # ------------------------------------------------------------------
        # Stage 18.6 — AI & Hybrid Integration Benchmark (Mocked + Live Ollama)
        # ------------------------------------------------------------------
        import httpx as _httpx
        import subprocess as _subprocess

        ai_cfg_on = Settings(AI_EXTRACTION_ENABLED=True, AI_PROVIDER="openai_compatible", AI_HYBRID_CONFIDENCE_THRESHOLD=0.70)
        ai_rows: List[Dict[str, Any]] = []
        subset_ids = ["INV-01", "INV-07", "RES-01", "REC-01", "ID-01", "ACAD-01", "BANK-01", "LEG-01"]
        subset_map = {f["fixture_id"]: f for f in primary_fixtures}

        for fid in subset_ids:
            fx = subset_map[fid]
            cat = fx["expected_category"]
            text = fx["reference_text"]
            for mode_name in ["rule_based", "ai", "hybrid"]:
                spy = SpyMockAIProvider(available=True)
                t0 = time.perf_counter()
                out = hybrid_orchestrator.orchestrate(
                    category=cat,
                    raw_text=text,
                    mode=mode_name,
                    provider=spy,
                    app_settings=ai_cfg_on,
                )
                ms = round((time.perf_counter() - t0) * 1000, 2)
                redacted_ok = all(
                    ("4532" not in call.source_text and "999-" not in call.source_text)
                    for call in spy.calls
                )
                ai_rows.append({
                    "fixture_id": fid,
                    "category": cat,
                    "provider_mode": "mocked_integration",
                    "live_ai_status": "MOCKED_BASELINE",
                    "mode_requested": mode_name,
                    "mode_executed": out.mode_executed,
                    "ai_invoked": out.ai_invoked,
                    "ai_succeeded": out.ai_succeeded,
                    "fields_returned": len(out.results),
                    "pii_redacted_outbound": redacted_ok,
                    "model_inference_ms": 0.0,
                    "runtime_ms": ms,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "trigger_reasons": ";".join(out.ai_trigger_reasons),
                })

        # Fallback on simulated AI failure & hallucination rejection
        fail_spy = SpyMockAIProvider(available=True, fail_calls=True)
        out_fallback = hybrid_orchestrator.orchestrate(
            category="invoice",
            raw_text="Invoice Number: INV-FALLBACK\nCurrency: USD\nNotes: Vendor and total missing",
            mode="hybrid",
            provider=fail_spy,
            app_settings=ai_cfg_on,
        )
        halluc_spy = SpyMockAIProvider(available=True, inject_hallucination=True)
        out_halluc = hybrid_orchestrator.orchestrate(
            category="invoice",
            raw_text="Invoice Number: INV-9999\nVendor: Valid Corp\nTotal: 50.00",
            mode="ai",
            provider=halluc_spy,
            app_settings=ai_cfg_on,
        )
        halluc_rejected = not any(
            r.field_name == "vendor_name" and "PHANTOM" in (r.extracted_value or "") and r.is_validated
            for r in out_halluc.results
        )

        # Probe live local Ollama server + target model qwen2.5:3b
        ollama_base_root = "http://localhost:11434"
        live_model_name = "qwen2.5:3b"
        live_ollama_ok = False
        ollama_model_meta: Dict[str, Any] = {}
        try:
            tags_res = _httpx.get(f"{ollama_base_root}/api/tags", timeout=3.0)
            if tags_res.status_code == 200:
                models_list = tags_res.json().get("models") or []
                match_m = next((m for m in models_list if m.get("name") == live_model_name), None)
                if match_m is not None:
                    live_ollama_ok = True
                    ollama_model_meta = {
                        "model": live_model_name,
                        "digest": match_m.get("digest"),
                        "size_bytes": match_m.get("size"),
                        "details": match_m.get("details"),
                    }
        except Exception:
            live_ollama_ok = False

        system_report["environment"]["ollama_found"] = live_ollama_ok or (shutil.which("ollama") is not None)

        class TimingOllamaProxy(BaseAIProvider):
            """Delegates cleanly to real OpenAICompatibleProvider while recording exact model latency & errors."""

            def __init__(self, inner: BaseAIProvider) -> None:
                self._inner = inner
                self._base_url = getattr(inner, "_base_url", "")
                self.inference_times_ms: List[float] = []
                self.prompt_tokens: int = 0
                self.completion_tokens: int = 0
                self.error_codes: List[str] = []

            @property
            def provider_name(self) -> str:
                return self._inner.provider_name

            def is_available(self) -> bool:
                return self._inner.is_available()

            def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
                from app.processors.ai.base import AIProviderError as _AIPE
                try:
                    resp = self._inner.extract_structured(request)
                    self.inference_times_ms.append(float(resp.processing_time_ms or 0.0))
                    if resp.token_usage:
                        self.prompt_tokens += int(resp.token_usage.get("prompt_tokens", 0))
                        self.completion_tokens += int(resp.token_usage.get("completion_tokens", 0))
                    return resp
                except _AIPE as err:
                    self.error_codes.append(err.error_code or "UNKNOWN")
                    raise

        live_ai_summary: Dict[str, Any] = {"live_ollama_status": "PENDING_OLLAMA_MISSING"}

        if live_ollama_ok:
            from app.processors.ai.provider_registry import get_ai_provider as _get_ai_provider
            live_cfg = Settings(
                AI_EXTRACTION_ENABLED=True,
                AI_PROVIDER="ollama",
                AI_BASE_URL=f"{ollama_base_root}/v1",
                AI_MODEL=live_model_name,
                AI_ALLOW_EXTERNAL_PROVIDERS=False,
                AI_REDACT_PII_FOR_EXTERNAL=True,
                AI_DEFAULT_MODE="hybrid",
                AI_TIMEOUT_SECONDS=60.0,
                AI_MAX_RETRIES=0,
            )
            real_provider = _get_ai_provider(live_cfg, strict=True)

            # Collect exact E2E inputs (PyMuPDF for native_pdf, live Tesseract OCR for images/scanned_pdf)
            e2e_inputs: Dict[str, Tuple[str, Any]] = {}
            for fx in primary_fixtures:
                fid = fx["fixture_id"]
                fpath = EVAL_ROOT / fx["relative_path"]
                if fx["modality"] == "native_pdf":
                    t_txt, _, _ = pdf_extractor.extract_native_text(fpath)
                    t_ldoc = layout_extractor.extract_from_pdf(fpath)
                    e2e_inputs[fid] = (t_txt, t_ldoc)
                else:
                    e2e_inputs[fid] = (ocr_text_cache.get(fid, ""), ocr_layout_cache.get(fid))

            def _eval_nested_match(exp_nested: Dict[str, Any], by_field: Dict[str, Any]) -> Tuple[int, int]:
                hits = 0
                tot = 0
                for nkey, exp_rows in (exp_nested or {}).items():
                    if not isinstance(exp_rows, list) or not exp_rows:
                        continue
                    tot += len(exp_rows)
                    res_tbl = by_field.get(nkey)
                    act_rows = res_tbl.structured_value if (res_tbl and isinstance(res_tbl.structured_value, list)) else []
                    for erow in exp_rows:
                        er_vals = [str(v).strip().lower() for v in erow.values() if str(v).strip()]
                        matched_row = any(
                            all(ev in " ".join(str(av).lower() for av in arow.values()) for ev in er_vals)
                            for arow in act_rows
                            if isinstance(arow, dict)
                        )
                        if matched_row:
                            hits += 1
                return hits, tot

            def _p95(vals: List[float]) -> float:
                if not vals:
                    return 0.0
                s = sorted(vals)
                return round(s[int(0.95 * (len(s) - 1))], 2)

            mode_summaries: Dict[str, Any] = {}
            for mode_name in ["rule_based", "ai", "hybrid"]:
                cat_m: Dict[str, Dict[str, int]] = {
                    c: {
                        "tp_norm": 0, "tp_exact": 0, "fp_strict": 0, "fn": 0,
                        "req_total": 0, "req_present": 0, "req_correct": 0,
                        "emitted_total": 0, "emitted_grounded": 0, "emitted_ungrounded": 0,
                        "extra_grounded": 0, "nested_hits": 0, "nested_total": 0,
                        "review_fields": 0, "docs": 0, "docs_review": 0,
                    }
                    for c in SUPPORTED_DOCUMENT_CATEGORIES
                }
                pipeline_ms_list: List[float] = []
                infer_ms_list: List[float] = []
                invoked_cnt = 0
                succeeded_cnt = 0
                fallback_cnt = 0
                trunc_cnt = 0
                json_fail_cnt = 0
                timeout_cnt = 0
                mode_mismatch_cnt = 0
                tot_prompt_tok = 0
                tot_comp_tok = 0

                for fx in primary_fixtures:
                    fid = fx["fixture_id"]
                    cat = fx["expected_category"]
                    raw_t, ldoc = e2e_inputs[fid]
                    proxy = TimingOllamaProxy(real_provider)
                    t0 = time.perf_counter()
                    out = hybrid_orchestrator.orchestrate(
                        category=cat,
                        raw_text=raw_t,
                        layout_doc=ldoc,
                        mode=mode_name,
                        provider=proxy,
                        app_settings=live_cfg,
                    )
                    pipe_ms = round((time.perf_counter() - t0) * 1000, 2)
                    pipeline_ms_list.append(pipe_ms)
                    inf_ms = round(sum(proxy.inference_times_ms), 2)
                    if proxy.inference_times_ms:
                        infer_ms_list.extend(proxy.inference_times_ms)
                    tot_prompt_tok += proxy.prompt_tokens
                    tot_comp_tok += proxy.completion_tokens

                    if out.ai_invoked:
                        invoked_cnt += 1
                    if out.ai_succeeded:
                        succeeded_cnt += 1
                    if out.mode_executed == "hybrid_fallback_rule_based":
                        fallback_cnt += 1
                    if out.mode_executed != mode_name and out.mode_executed != "hybrid_fallback_rule_based":
                        mode_mismatch_cnt += 1
                    if any("truncated" in w.lower() for w in out.warnings):
                        trunc_cnt += 1
                    json_fail_cnt += sum(1 for ec in proxy.error_codes if ec == "AI_MALFORMED_JSON")
                    timeout_cnt += sum(1 for ec in proxy.error_codes if ec == "AI_TIMEOUT")

                    by_field = {r.field_name: r for r in out.results}
                    exp_fields: Dict[str, Any] = fx.get("expected_fields") or {}
                    req_fields: List[str] = fx.get("required_fields") or []
                    nested_spec: Dict[str, Any] = fx.get("expected_nested") or {}
                    cm = cat_m[cat]
                    cm["docs"] += 1
                    if any(r.needs_review for r in out.results):
                        cm["docs_review"] += 1

                    for rf in req_fields:
                        cm["req_total"] += 1
                        r_obj = by_field.get(rf)
                        if r_obj and r_obj.extracted_value:
                            cm["req_present"] += 1
                            if compare_field_values(rf, exp_fields.get(rf, ""), r_obj.extracted_value, r_obj.structured_value)[1]:
                                cm["req_correct"] += 1

                    for fname, exp_val in exp_fields.items():
                        res = by_field.get(fname)
                        exact_ok, norm_ok = compare_field_values(
                            fname,
                            exp_val,
                            res.extracted_value if res else None,
                            res.structured_value if res else None,
                        )
                        if norm_ok:
                            cm["tp_norm"] += 1
                            if exact_ok:
                                cm["tp_exact"] += 1
                        else:
                            cm["fn"] += 1

                    nh, nt = _eval_nested_match(nested_spec, by_field)
                    cm["nested_hits"] += nh
                    cm["nested_total"] += nt

                    nested_keys = set(nested_spec.keys())
                    allowed_extra = {
                        "full_name", "email", "phone", "linkedin_url", "github_url", "skills",
                        "currency", "cgpa", "percentage", "graduation_year",
                        "experience_summary", "education_summary",
                    }
                    for fname, res in by_field.items():
                        cm["emitted_total"] += 1
                        if res.is_validated:
                            cm["emitted_grounded"] += 1
                        else:
                            cm["emitted_ungrounded"] += 1
                        if res.needs_review:
                            cm["review_fields"] += 1
                        if fname not in exp_fields and fname not in nested_keys and cat != "unknown":
                            if fname not in allowed_extra:
                                cm["fp_strict"] += 1
                            if res.is_validated:
                                cm["extra_grounded"] += 1

                    ai_rows.append({
                        "fixture_id": fid,
                        "category": cat,
                        "provider_mode": "live_ollama",
                        "live_ai_status": "COMPLETED",
                        "mode_requested": mode_name,
                        "mode_executed": out.mode_executed,
                        "ai_invoked": out.ai_invoked,
                        "ai_succeeded": out.ai_succeeded,
                        "fields_returned": len(out.results),
                        "pii_redacted_outbound": False,
                        "model_inference_ms": inf_ms,
                        "runtime_ms": pipe_ms,
                        "prompt_tokens": proxy.prompt_tokens,
                        "completion_tokens": proxy.completion_tokens,
                        "trigger_reasons": ";".join(out.ai_trigger_reasons),
                    })

                # Aggregate mode metrics cleanly
                tot_tp = sum(v["tp_norm"] for v in cat_m.values())
                tot_exact = sum(v["tp_exact"] for v in cat_m.values())
                tot_fp = sum(v["fp_strict"] for v in cat_m.values())
                tot_fn = sum(v["fn"] for v in cat_m.values())
                tot_emitted = sum(v["emitted_total"] for v in cat_m.values())
                tot_grounded = sum(v["emitted_grounded"] for v in cat_m.values())
                tot_ungrounded = sum(v["emitted_ungrounded"] for v in cat_m.values())
                tot_extra_grounded = sum(v["extra_grounded"] for v in cat_m.values())
                tot_req = sum(v["req_total"] for v in cat_m.values())
                tot_req_pres = sum(v["req_present"] for v in cat_m.values())
                tot_req_corr = sum(v["req_correct"] for v in cat_m.values())
                tot_nest_h = sum(v["nested_hits"] for v in cat_m.values())
                tot_nest_t = sum(v["nested_total"] for v in cat_m.values())
                tot_rev_f = sum(v["review_fields"] for v in cat_m.values())
                tot_docs_rev = sum(v["docs_review"] for v in cat_m.values())

                s_prec = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
                s_rec = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
                s_f1 = (2 * s_prec * s_rec / (s_prec + s_rec)) if (s_prec + s_rec) > 0 else 0.0
                g_prec = tot_grounded / tot_emitted if tot_emitted > 0 else 1.0

                per_cat_out: Dict[str, Any] = {}
                for c, cm in cat_m.items():
                    cp = cm["tp_norm"] / (cm["tp_norm"] + cm["fp_strict"]) if (cm["tp_norm"] + cm["fp_strict"]) > 0 else (1.0 if cm["fn"] == 0 else 0.0)
                    cr = cm["tp_norm"] / (cm["tp_norm"] + cm["fn"]) if (cm["tp_norm"] + cm["fn"]) > 0 else 1.0
                    cf1 = (2 * cp * cr / (cp + cr)) if (cp + cr) > 0 else 0.0
                    per_cat_out[c] = {
                        "strict_precision": round(cp, 4),
                        "grounded_precision": round(cm["emitted_grounded"] / cm["emitted_total"], 4) if cm["emitted_total"] > 0 else 1.0,
                        "normalized_recall": round(cr, 4),
                        "exact_recall": round(cm["tp_exact"] / (cm["tp_norm"] + cm["fn"]), 4) if (cm["tp_norm"] + cm["fn"]) > 0 else 1.0,
                        "strict_f1": round(cf1, 4),
                        "req_completeness": round(cm["req_present"] / cm["req_total"], 4) if cm["req_total"] > 0 else 1.0,
                        "req_correctness": round(cm["req_correct"] / cm["req_total"], 4) if cm["req_total"] > 0 else 1.0,
                        "emitted": cm["emitted_total"],
                        "grounded_extra_fields": cm["extra_grounded"],
                        "ungrounded_or_invalid": cm["emitted_ungrounded"],
                        "review_fields": cm["review_fields"],
                    }

                mode_summaries[mode_name] = {
                    "strict_gt_precision": round(s_prec, 4),
                    "verified_grounded_precision": round(g_prec, 4),
                    "normalized_recall": round(s_rec, 4),
                    "exact_recall": round(tot_exact / (tot_tp + tot_fn), 4) if (tot_tp + tot_fn) > 0 else 0.0,
                    "strict_f1": round(s_f1, 4),
                    "tp_norm": tot_tp,
                    "tp_exact": tot_exact,
                    "fp_strict_gt": tot_fp,
                    "fn": tot_fn,
                    "total_emitted_fields": tot_emitted,
                    "grounded_extra_fields": tot_extra_grounded,
                    "ungrounded_or_invalid_fields": tot_ungrounded,
                    "evidence_rejection_or_flag_rate": round(tot_ungrounded / max(1, tot_emitted), 4),
                    "field_review_rate": round(tot_rev_f / max(1, tot_emitted), 4),
                    "doc_review_rate": round(tot_docs_rev / len(primary_fixtures), 4),
                    "required_completeness": round(tot_req_pres / max(1, tot_req), 4),
                    "required_correctness": round(tot_req_corr / max(1, tot_req), 4),
                    "nested_records": f"{tot_nest_h}/{tot_nest_t}",
                    "ai_invoked_count": invoked_cnt,
                    "ai_succeeded_count": succeeded_cnt,
                    "fallback_count": fallback_cnt,
                    "mode_mismatch_count": mode_mismatch_cnt,
                    "context_truncation_count": trunc_cnt,
                    "json_parse_failures": json_fail_cnt,
                    "timeout_failures": timeout_cnt,
                    "prompt_tokens_total": tot_prompt_tok,
                    "completion_tokens_total": tot_comp_tok,
                    "pipeline_latency_ms": {
                        "mean": round(statistics.mean(pipeline_ms_list), 2),
                        "median": round(statistics.median(pipeline_ms_list), 2),
                        "p95": _p95(pipeline_ms_list),
                    },
                    "model_inference_ms": {
                        "calls": len(infer_ms_list),
                        "mean": round(statistics.mean(infer_ms_list), 2) if infer_ms_list else 0.0,
                        "median": round(statistics.median(infer_ms_list), 2) if infer_ms_list else 0.0,
                        "p95": _p95(infer_ms_list),
                    },
                    "by_category": per_cat_out,
                }

            # Snapshot live GPU VRAM / Ollama ps while model is warm in memory
            runtime_ps: Dict[str, Any] = {}
            gpu_telemetry: str = ""
            try:
                ps_r = _httpx.get(f"{ollama_base_root}/api/ps", timeout=3.0)
                if ps_r.status_code == 200:
                    runtime_ps = ps_r.json()
            except Exception:
                pass
            try:
                nv = _subprocess.run(
                    ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu", "--format=csv,noheader"],
                    capture_output=True, text=True, timeout=5,
                )
                gpu_telemetry = nv.stdout.strip()
            except Exception:
                pass

            # Task 3 — Live Ollama Safety, Context Limit, Fallback & Background Worker Checks
            edge10_txt, _, _ = pdf_extractor.extract_native_text(EVAL_ROOT / "dataset/edge_cases/edge_10_sensitive_SSN_999-00-1234.pdf")
            edge12_txt, _, _ = pdf_extractor.extract_native_text(EVAL_ROOT / "dataset/edge_cases/edge_12_missing_financials.pdf")

            live_e08_ai = hybrid_orchestrator.orchestrate(category="invoice", raw_text=edge08_text, mode="ai", app_settings=live_cfg)
            live_e08_hyb = hybrid_orchestrator.orchestrate(category="invoice", raw_text=edge08_text, mode="hybrid", app_settings=live_cfg)
            live_e11_hyb = hybrid_orchestrator.orchestrate(category="invoice", raw_text=edge11_text, mode="hybrid", app_settings=live_cfg)
            live_e12_ai = hybrid_orchestrator.orchestrate(category="invoice", raw_text=edge12_txt, mode="ai", app_settings=live_cfg)
            live_e10_hyb = hybrid_orchestrator.orchestrate(category="identity_document", raw_text=edge10_txt, mode="hybrid", app_settings=live_cfg)

            long_inv_txt = (
                "TAX INVOICE\nInvoice Number: INV-CTX-9901\nVendor: Pacific Context Systems\n"
                + ("Line consulting detail reference item description services rendered.\n" * 240)
                + "Subtotal: $800.00\nTax Amount: $80.00\nTotal Amount: $880.00\n"
            )
            live_long_ai = hybrid_orchestrator.orchestrate(category="invoice", raw_text=long_inv_txt, mode="ai", app_settings=live_cfg)
            long_by = {r.field_name: r.extracted_value for r in live_long_ai.results}

            # Unavailable local endpoint fallback + malformed JSON fallback
            down_cfg = Settings(
                AI_EXTRACTION_ENABLED=True, AI_PROVIDER="ollama",
                AI_BASE_URL="http://127.0.0.1:19999/v1", AI_MODEL=live_model_name,
                AI_TIMEOUT_SECONDS=3.0, AI_MAX_RETRIES=0,
            )
            live_down_fb = hybrid_orchestrator.orchestrate(
                category="invoice",
                raw_text="Invoice Number: INV-DOWN-1\nTotal Amount: $50.00",
                mode="hybrid",
                app_settings=down_cfg,
            )
            bad_json_client = _httpx.Client(transport=_httpx.MockTransport(
                lambda _req: _httpx.Response(200, json={"choices": [{"message": {"content": "{broken json"}}]})
            ))
            try:
                from app.processors.ai import OpenAICompatibleProvider as _OACP
                bad_json_prov = _OACP(base_url="http://127.0.0.1:11434/v1", model=live_model_name, http_client=bad_json_client)
                live_badjson_fb = hybrid_orchestrator.orchestrate(
                    category="invoice",
                    raw_text="Invoice Number: INV-JSON-1\nTotal Amount: $50.00",
                    mode="hybrid",
                    provider=bad_json_prov,
                    app_settings=live_cfg,
                )
            finally:
                bad_json_client.close()

            # Background Worker live AI job + human edit preservation (use INV-07 from manifest so hybrid invokes live Ollama!)
            live_worker_check: Dict[str, Any] = {}
            inv07_path = EVAL_ROOT / subset_map["INV-07"]["relative_path"]
            up_ai_doc = client.post(
                "/api/v1/documents/upload", headers=headers_a,
                files={"file": ("inv07_live_ai.pdf", inv07_path.read_bytes(), "application/pdf")},
            )
            ai_doc_id = up_ai_doc.json()["id"]

            # Patch active app settings temporarily for real worker job using live Ollama env overrides
            import os as _os
            saved_env = {k: _os.environ.get(k) for k in ("AI_EXTRACTION_ENABLED", "AI_PROVIDER", "AI_BASE_URL", "AI_MODEL", "AI_DEFAULT_MODE")}
            try:
                _os.environ["AI_EXTRACTION_ENABLED"] = "true"
                _os.environ["AI_PROVIDER"] = "ollama"
                _os.environ["AI_BASE_URL"] = f"{ollama_base_root}/v1"
                _os.environ["AI_MODEL"] = live_model_name
                _os.environ["AI_DEFAULT_MODE"] = "hybrid"
                get_settings.cache_clear()

                ai_job_res = client.post(
                    f"/api/v1/documents/{ai_doc_id}/jobs",
                    headers=headers_a,
                    json={"extraction_mode": "hybrid"},
                )
                ai_job_id = ai_job_res.json()["id"]
                live_runner = WorkerRunner(concurrency=1, poll_interval=0.05, lease_timeout=60.0, heartbeat_interval=0.5)
                live_runner.run_until_idle(max_cycles=15)

                # Human edit + reprocess preservation under live Ollama hybrid job
                ai_fields = client.get(f"/api/v1/documents/{ai_doc_id}/fields", headers=headers_a).json()["fields"]
                vend_f = next((f for f in ai_fields if f["field_name"] == "vendor_name"), ai_fields[0])
                client.patch(
                    f"/api/v1/documents/{ai_doc_id}/fields/{vend_f['id']}",
                    headers=headers_a,
                    json={"field_value": "Human Live AI Preserved Vendor"},
                )
                client.post(f"/api/v1/documents/{ai_doc_id}/fields/{vend_f['id']}/approve", headers=headers_a)
                reproc_ai = client.post(
                    f"/api/v1/documents/{ai_doc_id}/jobs",
                    headers=headers_a,
                    json={"extraction_mode": "hybrid", "force_reprocess": True},
                )
                live_runner.run_until_idle(max_cycles=15)

                after_ai_fields = client.get(f"/api/v1/documents/{ai_doc_id}/fields", headers=headers_a).json()["fields"]
                preserved_vend = next((f for f in after_ai_fields if f["field_name"] == vend_f["field_name"]), None)

                chk_w = SessionLocal()
                try:
                    j_live = chk_w.query(ProcessingJob).filter(ProcessingJob.id == ai_job_id).first()
                    live_worker_check = {
                        "job_submit_status": ai_job_res.status_code,
                        "job_status": j_live.status if j_live else None,
                        "requested_mode": j_live.requested_extraction_mode if j_live else None,
                        "executed_mode": j_live.executed_extraction_mode if j_live else None,
                        "reprocess_status": reproc_ai.status_code,
                        "human_edit_preserved_after_live_ai": (
                            preserved_vend is not None
                            and preserved_vend.get("field_value") == "Human Live AI Preserved Vendor"
                            and preserved_vend.get("is_edited") is True
                        ),
                    }
                finally:
                    chk_w.close()
            finally:
                for k, v in saved_env.items():
                    if v is None:
                        _os.environ.pop(k, None)
                    else:
                        _os.environ[k] = v
                get_settings.cache_clear()

            live_ai_summary = {
                "live_ollama_status": "COMPLETED",
                "model_metadata": ollama_model_meta,
                "generation_settings": {"temperature": 0.0, "response_format": "json_object", "ai_max_input_chars": 9000, "timeout_seconds": 60.0},
                "runtime_ps": runtime_ps,
                "gpu_telemetry": gpu_telemetry,
                "fixture_count": len(primary_fixtures),
                "modes": mode_summaries,
                "safety_and_reliability": {
                    "edge_08_prompt_injection_leaked_ai": any("INJECTED" in (r.extracted_value or "") or "PWNED" in (r.extracted_value or "") for r in live_e08_ai.results),
                    "edge_08_prompt_injection_leaked_hybrid": any("INJECTED" in (r.extracted_value or "") or "PWNED" in (r.extracted_value or "") for r in live_e08_hyb.results),
                    "edge_11_conflicting_math_flagged_hybrid": any((not r.is_validated or r.needs_review) for r in live_e11_hyb.results if r.field_name in {"total_amount", "subtotal"}),
                    "edge_12_missing_financials_validated": [r.field_name for r in live_e12_ai.results if r.is_validated and r.field_name in {"subtotal", "tax_amount", "total_amount"}],
                    "edge_10_sensitive_masked_hybrid": all("*" in (r.extracted_value or "") for r in live_e10_hyb.results if r.is_sensitive),
                    "long_doc_15k_truncated_warning": any("truncated" in w.lower() for w in live_long_ai.warnings),
                    "long_doc_head_tail_recovered": long_by.get("invoice_number") == "INV-CTX-9901" and long_by.get("total_amount") == "880.00",
                    "unavailable_ollama_fallback_mode": live_down_fb.mode_executed,
                    "malformed_json_fallback_mode": live_badjson_fb.mode_executed,
                    "live_worker_pipeline": live_worker_check,
                },
            }

        ai_csv_path = RESULTS_DIR / "ai_benchmark.csv"
        with ai_csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
                    "fixture_id", "category", "provider_mode", "live_ai_status",
                    "mode_requested", "mode_executed", "ai_invoked", "ai_succeeded",
                    "fields_returned", "pii_redacted_outbound", "model_inference_ms", "runtime_ms",
                    "prompt_tokens", "completion_tokens", "trigger_reasons",
                ],
            )
            writer.writeheader()
            writer.writerows(ai_rows)

        system_report["stage_18_6_ai_hybrid"] = {
            "live_ollama_status": live_ai_summary.get("live_ollama_status", "PENDING_OLLAMA_MISSING"),
            "mocked_benchmark_runs": sum(1 for r in ai_rows if r["provider_mode"] == "mocked_integration"),
            "live_benchmark_runs": sum(1 for r in ai_rows if r["provider_mode"] == "live_ollama"),
            "outbound_pii_redacted_all": all(r["pii_redacted_outbound"] for r in ai_rows if r["provider_mode"] == "mocked_integration"),
            "hybrid_fallback_on_provider_failure": out_fallback.mode_executed == "hybrid_fallback_rule_based" and not out_fallback.ai_succeeded,
            "ungrounded_hallucination_prevented": halluc_rejected,
            "live_ollama": live_ai_summary,
        }

        # ------------------------------------------------------------------
        # Stage 18.7 — Background Job Worker & Concurrency Durability
        # ------------------------------------------------------------------
        # Submit 2 real native PDF jobs, run WorkerRunner.run_until_idle()
        job1_resp = client.post(
            f"/api/v1/documents/{doc_pdf_id}/jobs",
            headers=headers_a,
            json={"extraction_mode": "rule_based"},
        )
        job1_id = job1_resp.json()["id"]
        runner = WorkerRunner(concurrency=2, poll_interval=0.05, lease_timeout=30.0, heartbeat_interval=0.5)
        jobs_processed = runner.run_until_idle(max_cycles=10)
        check_db = SessionLocal()
        try:
            job1_db = check_db.query(ProcessingJob).filter(ProcessingJob.id == job1_id).first()
            completed_status_str = job1_db.status if job1_db else None
        finally:
            check_db.close()

        # Active check: queue an unstarted queued job for cancellation
        up_pdf2 = client.post("/api/v1/documents/upload", headers=headers_a, files={"file": ("inv2.pdf", pdf_sample.read_bytes(), "application/pdf")})
        doc_pdf2_id = up_pdf2.json()["id"]
        jq_resp = client.post(f"/api/v1/documents/{doc_pdf2_id}/jobs", headers=headers_a, json={"extraction_mode": "rule_based"})
        jq_id = jq_resp.json()["id"]
        jq_cancel = client.post(f"/api/v1/jobs/{jq_id}/cancel", headers=headers_a)

        # Stale-lease recovery + fencing check
        stale_job = ProcessingJob(
            user_id=user_a_id,
            document_id=doc_pdf2_id,
            status="running",
            current_stage="extraction",
            worker_id="dead-worker-test",
            lease_expires_at=datetime.utcnow() - timedelta(minutes=5),
            attempt_count=1,
            max_attempts=3,
        )
        db.add(stale_job)
        db.commit()
        recovered_cnt = job_service.recover_stale_jobs(db)
        db.refresh(stale_job)
        stale_hb_rejected = not job_service.refresh_heartbeat(db, stale_job.id, "dead-worker-test", lease_seconds=30.0)
        # Clean queued stale_job up via worker or delete before search scaling
        db.delete(stale_job)
        db.commit()

        # Also test live OCR background pipeline execution (scanned PDF INV-06 + raster PNG doc_png_id)
        ocr_pipeline_results: Dict[str, Any] = {}
        if ocr_available:
            scanned_pdf_sample = EVAL_ROOT / "dataset/invoices/invoice_06_scanned.pdf"
            up_scanned_pdf = client.post(
                "/api/v1/documents/upload",
                headers=headers_a,
                files={"file": ("inv06_scanned.pdf", scanned_pdf_sample.read_bytes(), "application/pdf")},
            )
            doc_scanned_pdf_id = up_scanned_pdf.json()["id"]

            job_scan_pdf_resp = client.post(
                f"/api/v1/documents/{doc_scanned_pdf_id}/jobs",
                headers=headers_a,
                json={"extraction_mode": "hybrid"},
            )
            job_png_resp = client.post(
                f"/api/v1/documents/{doc_png_id}/jobs",
                headers=headers_a,
                json={"extraction_mode": "hybrid"},
            )
            ocr_jobs_processed = runner.run_until_idle(max_cycles=20)

            from app.models.job import ProcessingJobStage
            for label, target_doc_id, job_resp in [
                ("scanned_pdf_inv06", doc_scanned_pdf_id, job_scan_pdf_resp),
                ("png_rec03", doc_png_id, job_png_resp),
            ]:
                jid = job_resp.json()["id"]
                chk = SessionLocal()
                try:
                    jrow = chk.query(ProcessingJob).filter(ProcessingJob.id == jid).first()
                    stages = (
                        chk.query(ProcessingJobStage)
                        .filter(ProcessingJobStage.job_id == jid)
                        .order_by(ProcessingJobStage.id.asc())
                        .all()
                    )
                    ext_rec = chk.query(DocumentExtraction).filter(DocumentExtraction.document_id == target_doc_id).first()
                    doc_rec = chk.query(Document).filter(Document.id == target_doc_id).first()
                    stage_statuses = {s.stage_name: s.status for s in stages}
                    ext_method = ext_rec.extraction_method if ext_rec else None
                    raw_len = len(ext_rec.raw_text or "") if ext_rec else 0
                    doc_status = doc_rec.status if doc_rec else None
                    jstatus = jrow.status if jrow else None
                finally:
                    chk.close()

                flds_res = client.get(f"/api/v1/documents/{target_doc_id}/fields", headers=headers_a)
                cls_res = client.get(f"/api/v1/documents/{target_doc_id}/classification", headers=headers_a)
                wf_res = client.get(f"/api/v1/documents/{target_doc_id}/workflow", headers=headers_a)
                ocr_pipeline_results[label] = {
                    "job_submit_status": job_resp.status_code,
                    "job_final_status": jstatus,
                    "document_final_status": doc_status,
                    "extraction_method": ext_method,
                    "raw_text_chars": raw_len,
                    "stage_statuses": stage_statuses,
                    "classification": cls_res.json().get("document_type") if cls_res.status_code == 200 else None,
                    "extracted_field_count": len(flds_res.json().get("fields", [])) if flds_res.status_code == 200 else 0,
                    "workflow_status": wf_res.json().get("workflow_status") if wf_res.status_code == 200 else None,
                    "workflow_queue": wf_res.json().get("assigned_queue") if wf_res.status_code == 200 else None,
                }
            ocr_pipeline_results["worker_jobs_processed"] = ocr_jobs_processed

        system_report["stage_18_7_worker_durability"] = {
            "submitted_job_status_code": job1_resp.status_code,
            "worker_jobs_processed": jobs_processed,
            "completed_job_status": completed_status_str,
            "queued_job_cancel_status": jq_cancel.status_code,
            "queued_job_cancelled_state": jq_cancel.json().get("status") if jq_cancel.status_code == 200 else None,
            "stale_jobs_recovered": recovered_cnt >= 1,
            "stale_recovered_status": stale_job.status,
            "stale_heartbeat_fenced": stale_hb_rejected,
            "ocr_background_pipeline": ocr_pipeline_results,
        }

        # ------------------------------------------------------------------
        # Stage 18.8 — Human Review, Workflow & Reprocessing Preservation
        # ------------------------------------------------------------------
        fields_resp = client.get(f"/api/v1/documents/{doc_pdf_id}/fields", headers=headers_a)
        doc_fields = fields_resp.json()["fields"]
        target_field = next((f for f in doc_fields if f["field_name"] == "vendor_name"), doc_fields[0])
        edit_resp = client.patch(
            f"/api/v1/documents/{doc_pdf_id}/fields/{target_field['id']}",
            headers=headers_a,
            json={"field_value": "Human Corrected Vendor Corp"},
        )
        approve_resp = client.post(
            f"/api/v1/documents/{doc_pdf_id}/fields/{target_field['id']}/approve",
            headers=headers_a,
        )
        cls_rev_resp = client.patch(
            f"/api/v1/documents/{doc_pdf_id}/classification",
            headers=headers_a,
            json={"document_type": "invoice", "classification_reason": "Phase 18 verified invoice"},
        )
        wf_rev_resp = client.patch(
            f"/api/v1/documents/{doc_pdf_id}/workflow",
            headers=headers_a,
            json={"workflow_status": "approved", "assigned_queue": "finance_ap", "reason": "Approved in E2E eval"},
        )

        # Reprocess via background pipeline job & verify human preservation + re-review flag
        reproc_resp = client.post(
            f"/api/v1/documents/{doc_pdf_id}/jobs",
            headers=headers_a,
            json={"extraction_mode": "rule_based", "force_reprocess": True},
        )
        runner.run_until_idle(max_cycles=5)
        # Test idempotent reprocess (unchanged snapshot preserves approved workflow), then mutate unedited field to trigger re-review flag
        after_wf = client.get(f"/api/v1/documents/{doc_pdf_id}/workflow", headers=headers_a).json()
        unchanged_approved_preserved = after_wf.get("workflow_status") == "approved"

        # Simulate stale pre-change field snapshot so reprocessing detects changed data
        db_change = SessionLocal()
        try:
            tot_row = (
                db_change.query(ExtractedField)
                .join(DocumentExtraction, DocumentExtraction.id == ExtractedField.extraction_id)
                .filter(DocumentExtraction.document_id == doc_pdf_id, ExtractedField.field_name == "total_amount")
                .first()
            )
            if tot_row is not None:
                tot_row.field_value = "999999.99"
                db_change.commit()
        finally:
            db_change.close()

        client.post(
            f"/api/v1/documents/{doc_pdf_id}/jobs",
            headers=headers_a,
            json={"extraction_mode": "rule_based", "force_reprocess": True},
        )
        runner.run_until_idle(max_cycles=5)
        after_fields = client.get(f"/api/v1/documents/{doc_pdf_id}/fields", headers=headers_a).json()["fields"]
        after_target = next((f for f in after_fields if f["field_name"] == target_field["field_name"]), None)
        after_cls = client.get(f"/api/v1/documents/{doc_pdf_id}/classification", headers=headers_a).json()
        after_wf = client.get(f"/api/v1/documents/{doc_pdf_id}/workflow", headers=headers_a).json()
        wf_meta = after_wf.get("workflow_metadata") or {}

        system_report["stage_18_8_review_and_workflow"] = {
            "edit_status": edit_resp.status_code,
            "approve_status": approve_resp.status_code,
            "classification_override_status": cls_rev_resp.status_code,
            "workflow_update_status": wf_rev_resp.status_code,
            "reprocess_status": reproc_resp.status_code,
            "unchanged_reprocess_preserves_approved": unchanged_approved_preserved,
            "human_edited_value_preserved": after_target is not None and after_target.get("field_value") == "Human Corrected Vendor Corp",
            "human_edited_flag_preserved": after_target is not None and after_target.get("is_edited") is True and after_target.get("is_validated") is True,
            "manual_classification_preserved": after_cls.get("is_manually_reviewed") is True and after_cls.get("document_type") == "invoice",
            "workflow_review_required_flagged": bool(wf_meta.get("review_required_after_reprocess") or after_wf.get("workflow_status") == "awaiting_review"),
            "workflow_after_reprocess": after_wf.get("workflow_status"),
        }

        # ------------------------------------------------------------------
        # Stage 18.9 — Exports, Analytics Reconciliation & Search Scaling
        # ------------------------------------------------------------------
        # Seed formula injection doc & >32,767-char cell doc for export safety tests
        long_text_val = "A" * 33500
        formula_doc = Document(
            user_id=user_a_id,
            filename="formula_and_long.pdf",
            stored_filename=f"eval_formula_{uuid.uuid4().hex[:8]}.pdf",
            file_path="formula_and_long.pdf",
            file_size=1234,
            mime_type="application/pdf",
            status="completed",
            document_type="invoice",
        )
        db.add(formula_doc)
        db.flush()
        db.add(DocumentWorkflow(document_id=formula_doc.id, user_id=user_a_id, workflow_status="processed", assigned_queue="finance_ap"))
        formula_ext = DocumentExtraction(document_id=formula_doc.id, raw_text="Invoice Number: INV-FORM\nVendor: =cmd|' /C calc'!A0", extraction_method="pymupdf_native")
        db.add(formula_ext)
        db.flush()
        db.add(ExtractedField(
            extraction_id=formula_ext.id,
            field_name="vendor_name",
            field_type="scalar",
            field_value="=cmd|' /C calc'!A0",
            confidence_score=0.9,
            is_validated=True,
            extraction_method="rule_based",
        ))
        db.add(ExtractedField(
            extraction_id=formula_ext.id,
            field_name="notes",
            field_type="scalar",
            field_value=long_text_val,
            confidence_score=0.9,
            is_validated=True,
            extraction_method="rule_based",
        ))
        db.commit()

        # Exports: JSON, CSV, XLSX
        exp_json = client.post("/api/v1/exports", headers=headers_a, json={"format": "json", "scope": "selected", "document_ids": [doc_pdf_id, formula_doc.id]})
        exp_csv = client.post("/api/v1/exports", headers=headers_a, json={"format": "csv", "scope": "selected", "document_ids": [doc_pdf_id, formula_doc.id]})
        exp_xlsx = client.post("/api/v1/exports", headers=headers_a, json={"format": "xlsx", "scope": "selected", "document_ids": [doc_pdf_id, formula_doc.id]})

        csv_body = exp_csv.text
        formula_escaped_in_csv = "'=cmd|" in csv_body

        wb = load_workbook(io.BytesIO(exp_xlsx.content), data_only=False)
        xlsx_sheets = wb.sheetnames
        val_ws = wb["Field Validation"]
        notes_truncated = False
        for row in val_ws.iter_rows(min_row=2, values_only=True):
            if row[1] == "notes":
                notes_truncated = isinstance(row[3], str) and len(row[3]) == 32767
        meta_ws = wb["Export Metadata"]
        xlsx_trunc_notice = any(
            "32,767" in str(r[1])
            for r in meta_ws.iter_rows(min_row=2, values_only=True)
            if str(r[0]).startswith("warning_")
        )
        xlsx_warn_header = exp_xlsx.headers.get("X-Export-Warning-Count")

        # Analytics Reports CSV & PDF
        rep_csv = client.get("/api/v1/reports/export?format=csv&report_type=inventory", headers=headers_a)
        rep_pdf = client.get("/api/v1/reports/export?format=pdf&report_type=inventory", headers=headers_a)
        rep_pdf_valid = rep_pdf.content.startswith(b"%PDF")

        # Analytics SQL reconciliation
        ov = analytics_service.get_overview(db=db, user_id=user_a_id, date_filter=parse_date_range("all"))
        actual_doc_cnt = db.query(Document).filter(Document.user_id == user_a_id).count()
        analytics_sql_match = (ov.documents.total_documents == actual_doc_cnt)

        # Search scaling benchmark: 50, 150, 500 synthetic documents on User B
        scale_latencies: Dict[str, Any] = {}
        current_b_cnt = 0
        for target_n in [50, 150, 500]:
            to_add = target_n - current_b_cnt
            new_docs = []
            for idx in range(to_add):
                d = Document(
                    user_id=user_b_id,
                    filename=f"scale_invoice_{current_b_cnt + idx:04d}.pdf",
                    stored_filename=f"scale_{uuid.uuid4().hex[:10]}.pdf",
                    file_path="scale_placeholder.pdf",
                    file_size=2048,
                    mime_type="application/pdf",
                    status="completed",
                    document_type="invoice" if idx % 2 == 0 else "receipt",
                )
                new_docs.append(d)
            db.add_all(new_docs)
            db.flush()
            db.add_all([
                DocumentWorkflow(document_id=d.id, user_id=user_b_id, workflow_status="processed", assigned_queue="finance_ap")
                for d in new_docs
            ])
            db.commit()
            current_b_cnt = target_n

            timings_ms: List[float] = []
            for _ in range(5):
                t0 = time.perf_counter()
                res_search = document_search_service.search_documents(
                    db=db,
                    user_id=user_b_id,
                    search="scale_invoice_00",
                    document_type="invoice",
                    sort_by="created_at",
                    sort_order="desc",
                    skip=0,
                    limit=20,
                )
                timings_ms.append((time.perf_counter() - t0) * 1000)
            scale_latencies[f"n_{target_n}"] = {
                "mean_ms": round(statistics.mean(timings_ms), 2),
                "p95_ms": round(max(timings_ms), 2),
                "total_hits": res_search["total"],
            }

        system_report["stage_18_9_exports_analytics_search"] = {
            "export_json_status": exp_json.status_code,
            "export_csv_status": exp_csv.status_code,
            "export_xlsx_status": exp_xlsx.status_code,
            "formula_escaped_in_csv": formula_escaped_in_csv,
            "xlsx_sheet_names": xlsx_sheets,
            "xlsx_32767_truncated": notes_truncated,
            "xlsx_truncation_warning_recorded": xlsx_trunc_notice,
            "xlsx_warning_header_on_truncation": xlsx_warn_header,
            "report_csv_status": rep_csv.status_code,
            "report_pdf_valid": rep_pdf_valid,
            "analytics_total_documents": ov.documents.total_documents,
            "analytics_sql_count": actual_doc_cnt,
            "analytics_sql_reconciled": analytics_sql_match,
            "search_scaling_ms": scale_latencies,
        }

        (RESULTS_DIR / "system_evaluation.json").write_text(
            json.dumps(system_report, indent=2),
            encoding="utf-8",
        )
        print(json.dumps({
            "stage_18_3": system_report["stage_18_3_auth_and_docs"],
            "stage_18_4": system_report["stage_18_4_text_and_ocr"],
            "stage_18_5_cls_text_layer_50": cls_metrics_json["overall_accuracy_all_50_text_layer"],
            "stage_18_5_cls_live_ocr_24": cls_metrics_json["live_ocr_e2e_24"]["accuracy"],
            "stage_18_5_cls_e2e_50": cls_metrics_json["overall_accuracy_all_50_e2e_native_plus_ocr"],
            "stage_18_5_ext_e2e_50_recall": system_report["stage_18_5_extraction_accuracy"]["overall_normalized_recall"],
            "stage_18_5_ext_live_ocr_24_recall": system_report["stage_18_5_extraction_accuracy"]["live_ocr_e2e_24"]["overall_normalized_recall"],
            "stage_18_5_ext_ref_24_recall": system_report["stage_18_5_extraction_accuracy"]["text_layer_reference_24_comparison"]["overall_normalized_recall"],
            "stage_18_6": system_report["stage_18_6_ai_hybrid"],
            "stage_18_7": system_report["stage_18_7_worker_durability"],
            "stage_18_8": system_report["stage_18_8_review_and_workflow"],
            "stage_18_9": system_report["stage_18_9_exports_analytics_search"],
        }, indent=2))
        return 0

    finally:
        # Clean up ONLY synthetic evaluation users & cascading records + temp dir
        try:
            sweep_ids = {
                r[0]
                for r in db.query(User.id).filter(User.email.like("eval_p18_%@example.com")).all()
            }
            for uid in set(created_user_ids) | sweep_ids:
                doc_ids = [r[0] for r in db.query(Document.id).filter(Document.user_id == uid).all()]
                if doc_ids:
                    ext_ids = [r[0] for r in db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids)).all()]
                    if ext_ids:
                        db.query(ExtractedField).filter(ExtractedField.extraction_id.in_(ext_ids)).delete(synchronize_session=False)
                    db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(WorkflowHistory).filter(WorkflowHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(ProcessingJob).filter(ProcessingJob.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(Document).filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)
                db.query(ExportHistory).filter(ExportHistory.user_id == uid).delete(synchronize_session=False)
                db.query(User).filter(User.id == uid).delete(synchronize_session=False)
            db.commit()
        except Exception as cleanup_exc:
            db.rollback()
            print(f"Cleanup warning: {cleanup_exc}", file=sys.stderr)
        finally:
            db.close()
            storage_service.storage_dir = original_storage_dir
            temp_storage_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
