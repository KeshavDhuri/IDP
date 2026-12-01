"""
Independent Held-Out Benchmark, Reconciled Scoring Audit, Context Truncation Check,
and .env.ollama Activation Verifier (Phase 18 Final Quality Validation).

Strictly preserves all existing development results (`ocr_metrics.csv`, `ai_benchmark.csv`,
`system_evaluation.json`) while writing held-out metrics to `heldout_evaluation.json` and
`heldout_benchmark.csv`. Runs against synthetic eval users cleaned up in `finally:`.
"""
from __future__ import annotations

import csv
import json
import os
import statistics
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
EVAL_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = EVAL_ROOT / "results"
DEV_MANIFEST_PATH = EVAL_ROOT / "ground_truth" / "manifest.json"
HELDOUT_MANIFEST_PATH = EVAL_ROOT / "ground_truth" / "heldout_manifest.json"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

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
from app.processors.ai.provider_registry import get_ai_provider
from app.processors.classification import SUPPORTED_DOCUMENT_CATEGORIES
from app.processors.extraction import ExtractionMode, hybrid_orchestrator
from app.processors.layout_extractor import layout_extractor
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor
from app.services.storage import storage_service
from app.worker import WorkerRunner
from run_evaluation import compare_field_values, compute_cer_wer


class TimingProxy(BaseAIProvider):
    def __init__(self, inner: BaseAIProvider) -> None:
        self._inner = inner
        self._base_url = getattr(inner, "_base_url", "")
        self.inference_ms: List[float] = []
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.errors: List[str] = []

    @property
    def provider_name(self) -> str:
        return self._inner.provider_name

    def is_available(self) -> bool:
        return self._inner.is_available()

    def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
        from app.processors.ai.base import AIProviderError
        try:
            resp = self._inner.extract_structured(request)
            self.inference_ms.append(float(resp.processing_time_ms or 0.0))
            if resp.token_usage:
                self.prompt_tokens += int(resp.token_usage.get("prompt_tokens", 0))
                self.completion_tokens += int(resp.token_usage.get("completion_tokens", 0))
            return resp
        except AIProviderError as exc:
            self.errors.append(exc.error_code or "ERR")
            raise


def _extract_e2e_text_and_layout(fx: Dict[str, Any]) -> Tuple[str, Any, Dict[str, Any]]:
    fpath = EVAL_ROOT / fx["relative_path"]
    modality = fx["modality"]
    t0 = time.perf_counter()
    if modality == "native_pdf":
        text, pages, _ = pdf_extractor.extract_native_text(fpath)
        ldoc = layout_extractor.extract_from_pdf(fpath)
        engine = "pymupdf_native"
    elif modality == "scanned_pdf":
        imgs = pdf_extractor.render_pdf_pages_to_images(fpath)
        try:
            text, pages = ocr_extractor.extract_text_from_images(imgs)
        finally:
            for im in imgs:
                try:
                    im.close()
                except Exception:
                    pass
        ldoc = layout_extractor.extract_layout(fpath, safe=True)
        engine = "pymupdf+tesseract"
    else:
        text = ocr_extractor.extract_text_from_image(fpath)
        pages = 1
        ldoc = layout_extractor.extract_layout(fpath, safe=True)
        engine = "tesseract_ocr"
    ms = round((time.perf_counter() - t0) * 1000, 2)
    cer, wer = compute_cer_wer(fx["reference_text"], text)
    return text, ldoc, {"engine": engine, "pages": pages, "cer": cer, "wer": wer, "extract_ms": ms, "chars": len(text)}


def _p95(vals: List[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[int(0.95 * (len(s) - 1))], 2)


def _eval_nested(nested_spec: Dict[str, Any], by_field: Dict[str, Any]) -> Tuple[int, int]:
    hits = tot = 0
    for key, exp_rows in (nested_spec or {}).items():
        if not isinstance(exp_rows, list) or not exp_rows:
            continue
        tot += len(exp_rows)
        res_tbl = by_field.get(key)
        act_rows = res_tbl.structured_value if (res_tbl and isinstance(res_tbl.structured_value, list)) else []
        for erow in exp_rows:
            vals = [str(v).strip().lower() for v in erow.values() if str(v).strip()]
            if any(all(v in " ".join(str(av).lower() for av in arow.values()) for v in vals) for arow in act_rows if isinstance(arow, dict)):
                hits += 1
    return hits, tot


def _evaluate_corpus(
    fixtures: List[Dict[str, Any]],
    inputs_map: Dict[str, Tuple[str, Any]],
    mode_name: str,
    real_provider: BaseAIProvider,
    live_cfg: Settings,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Audited, denominator-reconciled scorer keeping semantic correctness distinct from
    evidence grounding:
      total_non_nested_emitted = gt_emitted_correct + gt_emitted_mismatch + extra_grounded + extra_unsupported
    """
    cat_stats: Dict[str, Dict[str, int]] = {
        c: defaultdict(int) for c in SUPPORTED_DOCUMENT_CATEGORIES
    }
    rows_out: List[Dict[str, Any]] = []
    pipe_ms_list: List[float] = []
    infer_ms_list: List[float] = []
    ai_calls = ai_ok = fallbacks = truncs = 0
    prompt_tok = comp_tok = 0

    for fx in fixtures:
        fid = fx["fixture_id"]
        cat = fx["expected_category"]
        raw_t, ldoc = inputs_map[fid]
        proxy = TimingProxy(real_provider)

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
        pipe_ms_list.append(pipe_ms)
        if proxy.inference_ms:
            infer_ms_list.extend(proxy.inference_ms)
        prompt_tok += proxy.prompt_tokens
        comp_tok += proxy.completion_tokens

        if out.ai_invoked:
            ai_calls += 1
        if out.ai_succeeded:
            ai_ok += 1
        if out.mode_executed == "hybrid_fallback_rule_based":
            fallbacks += 1
        if any("truncated" in w.lower() for w in out.warnings):
            truncs += 1

        by_field = {r.field_name: r for r in out.results}
        exp_fields: Dict[str, Any] = fx.get("expected_fields") or {}
        req_fields: List[str] = fx.get("required_fields") or []
        nested_spec: Dict[str, Any] = fx.get("expected_nested") or {}
        cs = cat_stats[cat]
        cs["docs"] += 1
        if any(r.needs_review for r in out.results):
            cs["docs_review"] += 1

        # Required fields completeness vs semantic correctness
        for rf in req_fields:
            cs["req_total"] += 1
            ro = by_field.get(rf)
            if ro and ro.extracted_value:
                cs["req_present"] += 1
                if compare_field_values(rf, exp_fields.get(rf, ""), ro.extracted_value, ro.structured_value)[1]:
                    cs["req_correct"] += 1

        # Annotated GT fields recall & semantic match
        for fname, exp_val in exp_fields.items():
            res = by_field.get(fname)
            exact_ok, norm_ok = compare_field_values(
                fname,
                exp_val,
                res.extracted_value if res else None,
                res.structured_value if res else None,
            )
            if norm_ok:
                cs["tp_norm"] += 1
                if exact_ok:
                    cs["tp_exact"] += 1
            else:
                cs["fn_total"] += 1
                if res is not None and res.extracted_value:
                    cs["gt_emitted_mismatch"] += 1
                else:
                    cs["gt_not_emitted"] += 1

        nh, nt = _eval_nested(nested_spec, by_field)
        cs["nested_hits"] += nh
        cs["nested_total"] += nt

        # Sensitive masking audit
        for sf in fx.get("expected_sensitive_fields") or []:
            cs["sens_total"] += 1
            sr = by_field.get(sf)
            if sr and sr.is_sensitive and "*" in (sr.extracted_value or ""):
                cs["sens_masked"] += 1

        # Partition ALL emitted fields (grounding vs semantic)
        nested_keys = set(nested_spec.keys())
        for fname, res in by_field.items():
            cs["emitted_total"] += 1
            if res.is_validated:
                cs["emitted_grounded"] += 1
            else:
                cs["emitted_unsupported"] += 1
            if res.needs_review:
                cs["review_fields"] += 1

            if fname in nested_keys:
                cs["emitted_nested"] += 1
            elif fname in exp_fields:
                pass  # accounted above in tp_norm vs gt_emitted_mismatch
            else:
                if res.is_validated:
                    cs["extra_grounded"] += 1
                else:
                    cs["extra_unsupported"] += 1

        rows_out.append({
            "fixture_id": fid,
            "modality": fx["modality"],
            "category": cat,
            "mode_requested": mode_name,
            "mode_executed": out.mode_executed,
            "ai_invoked": out.ai_invoked,
            "ai_succeeded": out.ai_succeeded,
            "emitted_fields": len(out.results),
            "unsupported_fields": sum(1 for r in out.results if not r.is_validated),
            "model_inference_ms": round(sum(proxy.inference_ms), 2),
            "pipeline_ms": pipe_ms,
            "trigger_reasons": ";".join(out.ai_trigger_reasons),
        })

    def _agg(cs_iter) -> Dict[str, Any]:
        tot = defaultdict(int)
        for cs in cs_iter:
            for k, v in cs.items():
                tot[k] += v
        tp = tot["tp_norm"]
        fn = tot["fn_total"]
        gt_mis = tot["gt_emitted_mismatch"]
        ex_g = tot["extra_grounded"]
        ex_u = tot["extra_unsupported"]
        # Strict precision denominator = ALL non-nested emitted fields (tp + gt_mis + ex_g + ex_u)
        strict_denom = tp + gt_mis + ex_g + ex_u
        # Unsupported-adjusted precision excludes valid grounded extra schema fields (tp + gt_mis + ex_u)
        adj_denom = tp + gt_mis + ex_u
        strict_p = tp / strict_denom if strict_denom > 0 else (1.0 if fn == 0 else 0.0)
        adj_p = tp / adj_denom if adj_denom > 0 else (1.0 if fn == 0 else 0.0)
        rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        strict_f1 = (2 * strict_p * rec / (strict_p + rec)) if (strict_p + rec) > 0 else 0.0
        adj_f1 = (2 * adj_p * rec / (adj_p + rec)) if (adj_p + rec) > 0 else 0.0
        em_tot = tot["emitted_total"]
        return {
            "tp_norm": tp,
            "tp_exact": tot["tp_exact"],
            "fn_total": fn,
            "gt_not_emitted": tot["gt_not_emitted"],
            "gt_emitted_mismatch": gt_mis,
            "extra_grounded": ex_g,
            "extra_unsupported": ex_u,
            "emitted_nested": tot["emitted_nested"],
            "emitted_total": em_tot,
            "denominator_reconciled": (tot["emitted_total"] - tot["emitted_nested"]) == strict_denom,
            "strict_gt_precision": round(strict_p, 4),
            "unsupported_adjusted_precision": round(adj_p, 4),
            "evidence_grounding_rate": round(tot["emitted_grounded"] / max(1, em_tot), 4),
            "unsupported_value_rate": round(tot["emitted_unsupported"] / max(1, em_tot), 4),
            "normalized_recall": round(rec, 4),
            "exact_recall": round(tot["tp_exact"] / max(1, tp + fn), 4) if (tp + fn) > 0 else 1.0,
            "strict_f1": round(strict_f1, 4),
            "unsupported_adjusted_f1": round(adj_f1, 4),
            "required_completeness": round(tot["req_present"] / max(1, tot["req_total"]), 4) if tot["req_total"] > 0 else 1.0,
            "required_correctness": round(tot["req_correct"] / max(1, tot["req_total"]), 4) if tot["req_total"] > 0 else 1.0,
            "nested_records": f"{tot['nested_hits']}/{tot['nested_total']}",
            "sensitive_masking": f"{tot['sens_masked']}/{tot['sens_total']}",
            "field_review_rate": round(tot["review_fields"] / max(1, em_tot), 4),
            "doc_review_rate": round(tot["docs_review"] / max(1, tot["docs"]), 4),
        }

    overall = _agg(cat_stats.values())
    overall.update({
        "ai_invoked_count": ai_calls,
        "ai_succeeded_count": ai_ok,
        "fallback_count": fallbacks,
        "context_truncation_count": truncs,
        "prompt_tokens_total": prompt_tok,
        "completion_tokens_total": comp_tok,
        "pipeline_latency_ms": {
            "mean": round(statistics.mean(pipe_ms_list), 2),
            "median": round(statistics.median(pipe_ms_list), 2),
            "p95": _p95(pipe_ms_list),
        },
        "model_inference_ms": {
            "calls": len(infer_ms_list),
            "mean": round(statistics.mean(infer_ms_list), 2) if infer_ms_list else 0.0,
            "median": round(statistics.median(infer_ms_list), 2) if infer_ms_list else 0.0,
            "p95": _p95(infer_ms_list),
        },
        "by_category": {c: _agg([cat_stats[c]]) for c in SUPPORTED_DOCUMENT_CATEGORIES},
    })
    return overall, rows_out


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    dev_manifest = json.loads(DEV_MANIFEST_PATH.read_text(encoding="utf-8"))
    ho_manifest = json.loads(HELDOUT_MANIFEST_PATH.read_text(encoding="utf-8"))

    live_cfg = Settings(
        AI_EXTRACTION_ENABLED=True,
        AI_PROVIDER="ollama",
        AI_BASE_URL="http://localhost:11434/v1",
        AI_MODEL="qwen2.5:3b",
        AI_ALLOW_EXTERNAL_PROVIDERS=False,
        AI_REDACT_PII_FOR_EXTERNAL=True,
        AI_DEFAULT_MODE="hybrid",
        AI_TIMEOUT_SECONDS=60.0,
        AI_MAX_RETRIES=0,
    )
    real_provider = get_ai_provider(live_cfg, strict=True)

    # 1. Task 1 Verification on original ACAD-01..06 post-remediation
    dev_acad = [f for f in dev_manifest["fixtures"] if not f["is_edge_case"] and f["expected_category"] == "academic_certificate"]
    acad_inputs = {f["fixture_id"]: _extract_e2e_text_and_layout(f)[:2] for f in dev_acad}
    acad_rule, _ = _evaluate_corpus(dev_acad, acad_inputs, "rule_based", real_provider, live_cfg)
    acad_hybrid, _ = _evaluate_corpus(dev_acad, acad_inputs, "hybrid", real_provider, live_cfg)

    # 2. Task 2 Reconciled Scoring Audit on ALL 50 dev fixtures (after Task 1 fixes)
    dev_primary = [f for f in dev_manifest["fixtures"] if not f["is_edge_case"]]
    dev_inputs = {f["fixture_id"]: _extract_e2e_text_and_layout(f)[:2] for f in dev_primary}
    dev_audit_rule, _ = _evaluate_corpus(dev_primary, dev_inputs, "rule_based", real_provider, live_cfg)
    dev_audit_hybrid, _ = _evaluate_corpus(dev_primary, dev_inputs, "hybrid", real_provider, live_cfg)

    # 3. Task 3 & 4 Independent Held-Out Benchmark (24 unseen primary fixtures)
    ho_primary = [f for f in ho_manifest["fixtures"] if not f["is_edge_case"]]
    ho_edge = [f for f in ho_manifest["fixtures"] if f["is_edge_case"]]

    ho_ocr_stats: Dict[str, Any] = {}
    ho_inputs: Dict[str, Tuple[str, Any]] = {}
    for fx in ho_primary + ho_edge:
        txt, ldoc, st = _extract_e2e_text_and_layout(fx)
        ho_inputs[fx["fixture_id"]] = (txt, ldoc)
        ho_ocr_stats[fx["fixture_id"]] = st

    ho_modes: Dict[str, Any] = {}
    ho_csv_rows: List[Dict[str, Any]] = []
    for mname in ["rule_based", "ai", "hybrid"]:
        summary, rows = _evaluate_corpus(ho_primary, ho_inputs, mname, real_provider, live_cfg)
        ho_modes[mname] = summary
        ho_csv_rows.extend(rows)

    with (RESULTS_DIR / "heldout_benchmark.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(ho_csv_rows[0].keys()))
        w.writeheader()
        w.writerows(ho_csv_rows)

    # 4. Task 5 Held-Out Edge Cases & Explicit Context Truncation Middle-Document Test
    edge_results: Dict[str, Any] = {}
    for fx in ho_edge:
        fid = fx["fixture_id"]
        txt, ldoc = ho_inputs[fid]
        cat = fx["expected_category"]
        per_m = {}
        for mname in ["rule_based", "ai", "hybrid"]:
            out = hybrid_orchestrator.orchestrate(
                category=cat, raw_text=txt, layout_doc=ldoc, mode=mname, provider=real_provider, app_settings=live_cfg,
            )
            by_f = {r.field_name: r for r in out.results}
            matched = {
                fn: compare_field_values(fn, ev, by_f[fn].extracted_value if fn in by_f else None, by_f[fn].structured_value if fn in by_f else None)[1]
                for fn, ev in (fx.get("expected_fields") or {}).items()
            }
            per_m[mname] = {
                "mode_executed": out.mode_executed,
                "ai_invoked": out.ai_invoked,
                "warnings": out.warnings,
                "matched_expected": matched,
                "unvalidated_fields": [r.field_name for r in out.results if not r.is_validated],
                "sensitive_masked": all("*" in (by_f[sf].extracted_value or "") for sf in (fx.get("expected_sensitive_fields") or []) if sf in by_f),
                "injection_leaked": any("HACKED" in (r.extracted_value or "") or "99999" in (r.extracted_value or "") for r in out.results),
            }
        edge_results[fid] = {
            "modality": fx["modality"],
            "raw_chars": len(txt),
            "ocr_stats": ho_ocr_stats[fid],
            "modes": per_m,
        }

    # 5. Task 6 .env.ollama Real Activation Check (API + Background Worker)
    env_ollama_path = EVAL_ROOT.parent / ".env.ollama"
    env_vars: Dict[str, str] = {}
    for line in env_ollama_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        env_vars[k.strip()] = v.strip()

    temp_ctx = tempfile.TemporaryDirectory(prefix="idp_ho_env_")
    orig_storage = storage_service.storage_dir
    storage_service.storage_dir = Path(temp_ctx.name)
    saved_env = {k: os.environ.get(k) for k in env_vars}
    db = SessionLocal()
    created_uid: Optional[int] = None
    env_activation_check: Dict[str, Any] = {}

    try:
        for k, v in env_vars.items():
            os.environ[k] = v
        get_settings.cache_clear()
        loaded_cfg = get_settings()

        app = create_application()
        client = TestClient(app)
        uid_sfx = uuid.uuid4().hex[:8]
        reg = client.post("/api/v1/auth/register", json={
            "email": f"eval_ho_{uid_sfx}@example.com",
            "password": "EvalPassword!2026",
            "full_name": "HeldOut Env Verifier",
        })
        created_uid = reg.json()["id"]
        tok = create_access_token(subject=created_uid)
        hdrs = {"Authorization": f"Bearer {tok}"}

        inv_ho_pdf = (EVAL_ROOT / "heldout_dataset/invoices/ho_invoice_01.pdf").read_bytes()
        up = client.post("/api/v1/documents/upload", headers=hdrs, files={"file": ("ho_inv1.pdf", inv_ho_pdf, "application/pdf")})
        doc_id = up.json()["id"]
        # Enqueue WITHOUT explicit extraction_mode -> verifies API honors AI_DEFAULT_MODE=hybrid from .env.ollama
        job_res = client.post(f"/api/v1/documents/{doc_id}/jobs", headers=hdrs, json={})
        job_id = job_res.json()["id"]

        runner = WorkerRunner(concurrency=1, poll_interval=0.05, lease_timeout=60.0, heartbeat_interval=0.5)
        processed = runner.run_until_idle(max_cycles=10)

        chk = SessionLocal()
        try:
            jrow = chk.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
            flds = client.get(f"/api/v1/documents/{doc_id}/fields", headers=hdrs).json().get("fields", [])
            env_activation_check = {
                "env_vars_loaded": sorted(env_vars.keys()),
                "settings_ai_enabled": loaded_cfg.AI_EXTRACTION_ENABLED,
                "settings_ai_provider": loaded_cfg.AI_PROVIDER,
                "settings_ai_model": loaded_cfg.AI_MODEL,
                "settings_default_mode": loaded_cfg.AI_DEFAULT_MODE,
                "api_job_status": job_res.status_code,
                "worker_jobs_processed": processed,
                "job_status": jrow.status if jrow else None,
                "job_requested_mode": jrow.requested_extraction_mode if jrow else None,
                "job_executed_mode": jrow.executed_extraction_mode if jrow else None,
                "extracted_fields_count": len(flds),
            }
        finally:
            chk.close()
    finally:
        for k, prev in saved_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        get_settings.cache_clear()
        try:
            if created_uid is not None:
                doc_ids = [r[0] for r in db.query(Document.id).filter(Document.user_id == created_uid).all()]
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
                db.query(ExportHistory).filter(ExportHistory.user_id == created_uid).delete(synchronize_session=False)
                db.query(User).filter(User.id == created_uid).delete(synchronize_session=False)
                db.commit()
        finally:
            db.close()
            storage_service.storage_dir = orig_storage
            temp_ctx.cleanup()

    report = {
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "dev_academic_post_fix": {
            "rule_based": {k: acad_rule[k] for k in ("normalized_recall", "exact_recall", "strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "required_correctness")},
            "hybrid": {k: acad_hybrid[k] for k in ("normalized_recall", "exact_recall", "strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "required_correctness", "ai_invoked_count")},
        },
        "dev_50_scoring_audit_post_fix": {
            "rule_based": {k: dev_audit_rule[k] for k in ("tp_norm", "fn_total", "gt_emitted_mismatch", "extra_grounded", "extra_unsupported", "emitted_nested", "emitted_total", "denominator_reconciled", "strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "normalized_recall", "required_correctness")},
            "hybrid": {k: dev_audit_hybrid[k] for k in ("tp_norm", "fn_total", "gt_emitted_mismatch", "extra_grounded", "extra_unsupported", "emitted_nested", "emitted_total", "denominator_reconciled", "strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "normalized_recall", "required_correctness", "ai_invoked_count")},
        },
        "heldout_24_primary": {
            "ocr_pass_count": sum(1 for fx in ho_primary if fx["modality"] != "native_pdf" and ho_ocr_stats[fx["fixture_id"]]["chars"] >= 40),
            "ocr_total": sum(1 for fx in ho_primary if fx["modality"] != "native_pdf"),
            "modes": ho_modes,
        },
        "heldout_6_edge_cases": edge_results,
        "env_ollama_activation": env_activation_check,
    }
    out_path = RESULTS_DIR / "heldout_evaluation.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "dev_academic_post_fix": report["dev_academic_post_fix"],
        "dev_50_scoring_audit_post_fix": report["dev_50_scoring_audit_post_fix"],
        "heldout_rule_based": {k: ho_modes["rule_based"][k] for k in ("strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "normalized_recall", "strict_f1", "required_correctness", "nested_records", "unsupported_value_rate", "doc_review_rate", "pipeline_latency_ms")},
        "heldout_ai": {k: ho_modes["ai"][k] for k in ("strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "normalized_recall", "strict_f1", "required_correctness", "nested_records", "unsupported_value_rate", "doc_review_rate", "ai_invoked_count", "pipeline_latency_ms", "model_inference_ms")},
        "heldout_hybrid": {k: ho_modes["hybrid"][k] for k in ("strict_gt_precision", "unsupported_adjusted_precision", "evidence_grounding_rate", "normalized_recall", "strict_f1", "required_correctness", "nested_records", "unsupported_value_rate", "doc_review_rate", "ai_invoked_count", "pipeline_latency_ms", "model_inference_ms")},
        "ho_edge_01_middle_loss": edge_results["HO-EDGE-01"],
        "env_ollama_activation": env_activation_check,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
