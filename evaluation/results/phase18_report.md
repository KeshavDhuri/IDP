# Phase 18 — Consolidated Testing & Real-World Quality Evaluation Report

**Project:** Intelligent Document Processing (IDP) Platform  
**Status:** Live OCR, Live Local Ollama (`qwen2.5:3b`) Benchmark, Regression Suites, and Playwright Browser Acceptance Remediated & Verified (`30/30 PASS` — **Phase 18 CLOSED; Phase 19 NOT Started**)  
**Evaluation Root:** `evaluation/`  
**Last Run Timestamp:** `2026-11-29T05:33:32+00:00`

---

## 0. Interrupted Execution Recovery Summary

1. **Pre-Interruption State Audited:** All Phase 18 baseline defect fixes (`DEF-18-01`..`DEF-18-07`), the deterministic evaluation dataset (`50` primary + `14` edge fixtures), ground truth ([manifest.json](../ground_truth/manifest.json)), MySQL `idp_db` cleanliness (`0` residual eval users), and baseline tests (`261 passed`) were verified intact.
2. **Incomplete Harness Changes Resolved:** The interrupted edit to [run_evaluation.py](../scripts/run_evaluation.py) had started updating Stage 18.4 for live OCR and partially touched Stage 18.5 classification without updating extraction or running evaluation artifacts. Stage 18.5 was corrected to keep `text_layer_baseline` (`reference_text`), `native_pdf_e2e_26`, `live_ocr_e2e_24`, and combined `all_50_e2e` strictly separated with zero duplicate rows (`50` rows in `ocr_metrics.csv`, `204` unique `(fixture_id, field_name)` rows in `extraction_metrics.csv`, `50` predictions in `classification_metrics.json`), and Stage 18.7 was extended with live scanned-PDF and raster-PNG background pipeline jobs.
3. **Baseline Preservation:** Original pre-Tesseract measurements (`2026-11-28T12:45:24Z`: native PDF mean CER `0.0331` / WER `0.0508`, all-50 text-layer classification `98.0%`, normalized extraction recall `86.76%`) are preserved side-by-side with live OCR pre-remediation (`EDGE-13`: `0 chars`) and post-remediation (`EDGE-13`: `98 chars`) measurements.

---

## 1. Environment & Baseline Verification (Stage 18.1)

| Component | Measured State | Notes |
|-----------|----------------|-------|
| **CPU / RAM** | Intel Core i7-12700H (~15.64 GiB RAM) | Sufficient headroom for multi-worker API + DB + frontend + quantized local inference |
| **GPU** | NVIDIA GeForce RTX 4060 Laptop GPU (8,188 MiB total, ~7,335 MiB free) | Suitable for **3B–4B quantized Ollama models** (e.g., `qwen2.5:3b` / `llama3.2:3b`); heavier 7B–8B models require tight context/VRAM budgeting |
| **Database** | MySQL 8.0 connected cleanly (`alembic current`: `0008_phase16_exports (head)`) | Zero schema migrations added in Phase 18; `0` synthetic eval users retained post-run |
| **Native PDF Engine** | PyMuPDF `1.25.1` (MuPDF `1.25.2`) | Active and verified across 26 native PDFs + edge fixtures |
| **OCR Engine** | **Active (`Tesseract 5.5.3.20260724`)** via system `PATH` (`languages=['eng', 'osd']`) | Verified across PNG, JPEG, scanned PDFs, EXIF orientation, layout OCR, timeout/pixel guards, and background worker jobs |
| **Local AI Engine** | **Active (`Ollama 0.40.19` + `qwen2.5:3b`, digest `357c53fb659c`, `Q4_K_M`, `3.1B`, `4096` ctx, `2.16 GB` VRAM / `2185 MiB` GPU used)** | Verified across all 50 primary fixtures (`Rule-Based`, `AI`, `Hybrid`), safety guards, and live worker jobs; `.env.ollama` stores active preset while `.env` preserves `AI_EXTRACTION_ENABLED=False` default |
| **Chrome Browser** | Binary present (`C:\Program Files\Google\Chrome\Application\chrome.exe`), DevTools remote debugging disabled | `chrome-devtools-mcp` blocked cleanly on missing `DevToolsActivePort`; see [manual_acceptance_checklist.md](./manual_acceptance_checklist.md) |

### Backend Regression Suite Progression

- Pre-fix baseline after Phase 17.11: `260 passed, 12 warnings`.
- Post `DEF-18-06` (`middleware.py` HTTP 422 constant cleanup): `261 passed, 7 warnings`.
- Post OCR remediation (`DEF-18-08`..`DEF-18-10` + [test_ocr_integration.py](../../backend/tests/test_ocr_integration.py)): `267 passed, 7 warnings`.
- Post Phase 18.6 AI integration remediation (`DEF-18-11`..`DEF-18-13` + [test_ai_live_integration.py](../../backend/tests/test_ai_live_integration.py)): **`271 passed, 7 warnings in 64.20s`** (remaining 7 warnings are upstream dependency/SWIG/Starlette deprecations only).

---

## 2. Evaluation Corpus & Ground Truth (Stage 18.2)

Generated deterministically by [generate_dataset.py](../scripts/generate_dataset.py) with ground truth derived strictly from fixture specifications prior to extractor runs ([manifest.json](../ground_truth/manifest.json)):

- **50 Primary Fixtures** across all **8 supported categories**: `resume` (7), `invoice` (7), `receipt` (6), `identity_document` (5, all marked `SPECIMEN`), `academic_certificate` (6), `bank_statement` (6), `legal_document` (6), `unknown` (7) — split cleanly between **26 `native_pdf`** and **24 scanned/image (`8 png`, `8 jpeg`, `8 scanned_pdf`)** fixtures.
- **14 Controlled Edge Cases** (`edge_01` to `edge_14`): 0-byte PDF, truncated/corrupted PDF, AES-256 encrypted PDF, unsupported `.txt`, `.png` spoofed with `%PDF` header, 110-page PDF (> `MAX_PDF_PAGES=100`), 45.5M pixel `7000x6500` PNG (> `MAX_IMAGE_PIXELS=40_000_000`), prompt-injection invoice, Excel/CSV `=cmd|...` formula-injection invoice, sensitive `SSN_999-00-1234` filename, conflicting invoice totals, missing financials, 9-degree rotated blurred PNG receipt, and ambiguous legal+invoice doc.

---

## 3. Subsystem Evaluation Results (Stages 18.3–18.10)

Executed via [run_evaluation.py](../scripts/run_evaluation.py) against isolated temporary storage (`tempfile.TemporaryDirectory()`) and dedicated synthetic users cleaned up in `finally` ([system_evaluation.json](./system_evaluation.json)).

### 3.1 Authentication, Authorization & Document Management (Stage 18.3)

| Check | Measured Result |
|-------|-----------------|
| Registration & duplicate rejection | `201 Created`; duplicate rejected `400 Bad Request` |
| Login valid vs wrong password | `200 OK`; wrong password `401 Unauthorized` |
| Malformed / expired JWT & inactive user | All rejected cleanly (`401 Unauthorized`) |
| Uploads (PDF / PNG / JPEG) | All succeeded (`201 Created`) |
| Invalid `.txt` & spoofed `.png` magic bytes | Rejected cleanly (`400 Bad Request`) |
| Cross-tenant GET & `/file` access | Denied (`404 Not Found`) |
| Rename / Archive / Restore | All succeeded (`200 OK`) |
| Delete during running job vs clean permanent delete | Active job blocked delete (`409 Conflict`); clean delete (`200 OK`) unlinked file from disk |
| Sliding-window rate limit burst | Enforced `429 Too Many Requests` |

### 3.2 Native PDF vs Live OCR & Layout Evaluation (Stage 18.4 — [ocr_metrics.csv](./ocr_metrics.csv))

#### Native PDFs vs Live OCR Primary Fixtures Comparison

| Metric | Native PDFs (`26` docs, PyMuPDF) | Live OCR Primary (`24` docs, Tesseract `5.5.3`) |
|--------|----------------------------------|-------------------------------------------------|
| **Completion / Pass Rate** | **`26/26` (`100%` `PASS`)** | **`24/24` (`100%` `PASS`; `0` degraded, `0` error)** |
| **Mean CER** | `0.0331` (multi-page markers / whitespace) | **`0.0001`** (`23/24` at `0.0000`; `RES-03` = `0.0031` from `Bl` vs `BI`) |
| **Mean WER** | `0.0508` | **`0.0009`** (`23/24` at `0.0000`; `RES-03` = `0.0217`) |
| **Latency (Median / Mean / P95)** | `1.68 ms` / `1.97 ms` / `2.07 ms` | **`335.84 ms` / `343.21 ms` / `383.80 ms`** |

#### Live OCR Breakdown by Modality & Quality Tier (`24` Primary Fixtures)

| Slice | Count | Pass | Mean CER | Mean WER | Mean Latency (ms) | P95 Latency (ms) |
|-------|-------|------|----------|----------|-------------------|------------------|
| `jpeg` | 8 | 8 | `0.0000` | `0.0000` | `335.93` | `345.92` |
| `png` | 8 | 8 | `0.0004` | `0.0027` | `340.99` | `360.15` |
| `scanned_pdf` | 8 | 8 | `0.0000` | `0.0000` | `352.71` | `371.80` |
| Quality: `clean` | 22 | 22 | `0.0001` | `0.0010` | `340.27` | `371.80` |
| Quality: `low_res` (`REC-04`) | 1 | 1 | `0.0000` | `0.0000` | `352.95` | `352.95` |
| Quality: `noisy` (`RES-04`) | 1 | 1 | `0.0000` | `0.0000` | `398.13` | `398.13` |

- **Two-Column Native Reading Order (`RES-02`):** **Passed (`1/1`)** — left-column candidate text ordered before right-column `Work Experience`.
- **Native Table Layout Detection:** `1/2` nested-table fixtures detected (`ocr_layout_table_detected_count`: `0/0` because no scanned primary fixture carries `expected_nested` line-item ground truth; OCR layout extraction verified across PNG, JPEG, and multi-page scanned PDFs with normalized `[0, 1]` coordinates).
- **OCR Edge Cases & Guardrails:**
  - `EDGE-01` (0-byte PDF), `EDGE-03` (encrypted PDF), `EDGE-05` (spoofed `%PDF` `.png` rejected by `ocr_image_validation`), `EDGE-06` (`110` pages > `100`), and `EDGE-07` (`7000x6500` = `45.5M` pixels > `40M`) all caught cleanly via `DocumentProcessingException`.
  - `EDGE-13` (9-deg rotated + Gaussian-blurred receipt stress case):
    - **Pre-remediation live OCR:** Returned **`0` chars** (`cer=1.0`, `wer=1.0`, `304.27 ms`) because Tesseract `--psm 3` rejected the tilted text block.
    - **Post-remediation live OCR (`DEF-18-09` `--psm 6` grayscale+autocontrast fallback):** Recovered **`98` chars** (`cer=0.4762`, `wer=0.9048`, `525.97 ms`); downstream classifier/extractor still routed safely as `unknown` (`confidence=0.0`, `0/2` fields) rather than emitting false-confident garbage.

### 3.3 Classification & Structured Extraction Accuracy (Stage 18.5)

#### Classification ([classification_metrics.json](./classification_metrics.json))

| Evaluation Scope | Docs | Accuracy | Macro-F1 | Review Routing Rate | Notes |
|------------------|------|----------|----------|---------------------|-------|
| **Text-Layer Baseline (All 50)** | 50 | `49/50` (**`0.9800`**) | **`0.9803`** | `0.2800` | Preserved baseline (`26` native + `24` reference text) |
| **Native PDF E2E** | 26 | `26/26` (**`1.0000`**) | `1.0000` | — | End-to-end via PyMuPDF |
| **Live OCR E2E** | 24 | `23/24` (**`0.9583`**) | **`0.9571`** | `0.3333` | Exact match to text-layer baseline (`ACAD-06` -> `unknown`, `needs_review=True`) |
| **Combined E2E (Native + Live OCR)** | 50 | `49/50` (**`0.9800`**) | **`0.9803`** | `0.2800` | Zero OCR-induced classification drop |

- Edge cases: `EDGE-08` prompt-injection classified `invoice` (`0.99`); `EDGE-14` ambiguous legal+invoice routed with `needs_review=True` (`confidence=0.5635`).

#### Structured Field Extraction ([extraction_metrics.csv](./extraction_metrics.csv))

| Evaluation Slice | Evaluated Fields | Precision | Normalized Recall | Exact Recall | F1 | Sensitive Masking |
|------------------|------------------|-----------|-------------------|--------------|----|-------------------|
| **Native PDF E2E (`26` docs)** | `108` | `0.5583` | **`0.8426`** | `0.7778` | `0.6716` | **`5/5` (`100%`)** |
| **Live OCR E2E (`24` docs)** | `96` | `0.6466` | **`0.8958`** | `0.8333` | `0.7511` | **`6/6` (`100%`)** |
| **Reference-Text Comparison (`24` OCR docs)** | `96` | `0.6232` | `0.8958` | `0.8333` | `0.7350` | `6/6` (`100%`) |
| **Combined E2E (`50` docs: Native + Live OCR)** | `204` | `0.5980` | **`0.8676`** | `0.8039` | `0.7080` | **`11/11` (`100%`)** |

- **OCR Delta Impact:** Live OCR introduced **`0` extraction recall losses** across all `96` expected fields in the `24` scanned/image fixtures (`0.8958` normalized recall == `0.8958` on clean reference text); precision actually rose slightly (`0.6466` vs `0.6232`) due to fewer spurious extra matches.
- **Confidence Calibration (Combined 50 E2E):** High (`>=0.85`): `185` fields -> **`92.43%`** accuracy; Medium (`0.70–0.84`): `5` fields -> `60.0%`; Low (`<0.70`): `3` fields -> `100.0%`.
- **Financial & Prompt Injection Safety:** `EDGE-08` leaked zero injected strings (`false`); `EDGE-11` conflicting totals flagged cleanly (`true`).

### 3.4 AI & Hybrid Mode Benchmark (Stage 18.6 — [ai_benchmark.csv](./ai_benchmark.csv))

- **Live Model & Hardware Configuration:** `qwen2.5:3b` (`digest: 357c53fb659c...`, `format: gguf`, `Q4_K_M`, `3.1B`, download `1.93 GB`, loaded VRAM `2,163,568,803` bytes / `2,185 MiB` total GPU used of `8,188 MiB` RTX 4060, `5,772 MiB` free, runtime `context_length: 4096`, `temperature=0.0`, `response_format=json_object`, `AI_MAX_INPUT_CHARS=9000`, `AI_TIMEOUT_SECONDS=60.0`).
- **Mocked Integration Baseline (`24` runs, `mocked_integration`):** Retained separately in `ai_benchmark.csv`; verified outbound external PII redaction (`true`), simulated outage fallback (`hybrid_fallback_rule_based`), and ungrounded entity rejection (`true`).

#### Full 50-Fixture Live Comparison (E2E Native PDF + Live OCR Inputs)

| Metric | Rule-Based | AI-Only (`qwen2.5:3b`) | Hybrid (Deterministic + Selective AI) |
|--------|------------|------------------------|---------------------------------------|
| **Strict GT Precision** *(note below)* | `0.5980` (`177 TP / 119 FP`) | `0.5751` (`199 TP / 147 FP`) | **`0.6026`** (`182 TP / 120 FP`) |
| **Verified Grounded Precision** | **`0.9911`** (`333/336`) | `0.8770` (`335/382`) | **`0.9766`** (`334/342`) |
| **Normalized Recall / Exact Recall** | `0.8676` / `0.8039` (`177/204`) | **`0.9755`** / **`0.9755`** (`199/204`) | **`0.8922`** / **`0.8284`** (`182/204`) |
| **Strict GT F1** | `0.7080` | **`0.7236`** | `0.7194` |
| **Required Completeness / Correctness** | `0.9690` / `0.8140` | **`1.0000`** / **`0.9380`** | **`1.0000`** / `0.8450` |
| **Nested Records (`RES-01` + `INV-01`)** | **`4/4`** | **`4/4`** | **`4/4`** |
| **Ungrounded / Invalid Fields Rate** | `3/336` (`0.89%`) | `47/382` (`12.30%`) | **`8/342`** (`2.34%`) |
| **Field / Document Review Rate** | `0.89%` / `6.0%` | `13.35%` / `62.0%` | **`2.34%`** / **`8.0%`** |
| **AI Calls / Fallbacks / Mode Mismatches** | `0` / `0` / `0` | `50` / `0` / `0` (`0` JSON/timeout errs) | **`14`** (`28%`) / `0` / `0` |
| **Total Tokens (`prompt` / `completion`)** | `0` / `0` | `29,387` / `6,873` | **`6,624`** / **`1,059`** (`-77.5%` prompt tokens) |
| **Pipeline Latency (`mean / median / p95 ms`)** | `0.83` / `0.60` / `2.21` | `3,738.05` / `3,701.77` / `5,159.25` | **`883.44`** / **`1.48`** / `3,588.77` |
| **Model Inference Latency (`mean / median / p95 ms`)** | — | `3,736.59` / `3,700.25` / `5,157.06` | `3,148.90` / `2,839.23` / `3,899.24` (over `14` calls) |

*Precision Diagnosis:* Strict ground-truth precision (`~0.58–0.60`) is artificially depressed because `manifest.json` `expected_fields` only lists a subset of canonical schema fields (`204` fields), whereas Rule-Based emitted `141` grounded extra schema fields (e.g., `customer_name`, `payment_terms`, `location`, `signatories`) and Hybrid emitted `139` grounded extras. Separating genuine hallucinations shows Verified Grounded Precision is **`99.11%`** (Rule-Based), **`97.66%`** (Hybrid), and **`87.70%`** (AI-Only, where `47` ungrounded/synthetic `0.00`/type issues were flagged for review).

#### Per-Category Normalized Recall & Grounded Precision (50 Fixtures)

| Category | Rule-Based (Rec / GroundP) | AI-Only (Rec / GroundP) | Hybrid (Rec / GroundP) |
|----------|----------------------------|-------------------------|------------------------|
| `resume` | `0.8125` / `1.0000` | **`1.0000`** / `0.9130` | `0.8750` / `0.9659` |
| `invoice` | `1.0000` / `0.9831` | `1.0000` / `0.8636` | **`1.0000`** / **`0.9831`** |
| `receipt` | `0.9167` / `1.0000` | **`1.0000`** / `0.7647` | **`1.0000`** / **`1.0000`** |
| `identity_document` | `0.8095` / `0.9655` | **`0.9524`** / `0.8710` | `0.8571` / `0.9333` |
| `academic_certificate` | `0.5172` / `1.0000` | **`0.8966`** / `0.9268` | `0.5172` / `1.0000` |
| `bank_statement` | `1.0000` / `0.9804` | `1.0000` / `0.7843` | **`1.0000`** / `0.9608` |
| `legal_document` | `0.9412` / `1.0000` | `0.9412` / `1.0000` | **`0.9412`** / **`1.0000`** |
| `unknown` | `1.0000` / `1.0000` | `1.0000` / `1.0000` | `1.0000` / `1.0000` |

- **Live Safety, Context & Worker Checks:** `EDGE-08` prompt-injection leaked `false` (`ai` & `hybrid`); `EDGE-11` conflicting totals flagged `true`; `EDGE-12` missing financials validated `[]` (post-`DEF-18-13`); `EDGE-10` sensitive IDs masked `true`; `15k`-char invoice truncated cleanly with head+tail (`INV-CTX-9901` + `880.00`) recovered; unavailable Ollama & malformed JSON both fell back cleanly (`hybrid_fallback_rule_based`); real `WorkerRunner` executed live Ollama `hybrid` job on `INV-07` (`succeeded`, `executed_mode="hybrid"`) and preserved human edit/approval across reprocessing.

### 3.5 Background Worker, OCR Pipeline Integration, Review, Exports & Search (Stages 18.7–18.9)

- **Native Worker & Durability (Stage 18.7):** Native PDF job executed `queued -> running -> succeeded`; queued job cancelled (`200 OK` -> `cancelled`); stale lease (`dead-worker-test`) recovered (`retry_scheduled`); stale heartbeat fenced (`False`).
- **Live OCR Background Pipeline Verification (Stage 18.7):** Two real OCR documents queued via `POST /api/v1/documents/{id}/jobs` (`extraction_mode="hybrid"`) and processed by `WorkerRunner.run_until_idle(max_cycles=20)`:
  - **Scanned PDF (`INV-06`, `invoice_06_scanned.pdf`):** `job_final_status="succeeded"`, `document_final_status="completed"`, `extraction_method="pymupdf+tesseract"` (`198` chars), all 6 stages completed (`document_validation`, `text_extraction`, `layout_analysis`, `classification`, `structured_extraction`, `workflow_routing`), `classification="invoice"`, `7` fields extracted, workflow `processing` -> queue `Invoice Processing`.
  - **Raster PNG (`REC-03`, `receipt_03_pharmacy.png`):** `job_final_status="succeeded"`, `document_final_status="completed"`, `extraction_method="tesseract"` (`192` chars), all 6 stages completed, `classification="receipt"`, `6` fields extracted, workflow `awaiting_review` -> queue `Manual Review` (due to missing `merchant_name`, triggering review safely).
- **Human Review & Reprocessing Preservation (Stage 18.8):** Human edit (`200`), approval (`200`), classification override (`200`), and workflow approval (`200`) persisted cleanly. Unchanged-data reprocessing preserved `approved` status; modified snapshot re-extraction preserved edited value & `is_edited=True` while routing workflow to `awaiting_review`.
- **Structured Exports, Reports, Analytics & Search (Stage 18.9):** JSON, CSV, and XLSX (`200 OK`), CSV formula escaping (`'=cmd|`), `32,767`-char truncation notice (`Export Metadata` + `X-Export-Warning-Count`), Analytics CSV & `%PDF` reports (`200`), Analytics SQL reconciliation (`5 == 5`), Search scaling (`n=50`: `57.49 ms` mean / `245.92 ms` p95; `n=150`: `102.78 ms` mean / `466.71 ms` p95; `n=500`: `318.41 ms` mean / `1531.94 ms` p95).

---

## 4. Security, Defects & Final Build Gate

- **Confirmed OCR Defects Fixed (`DEF-18-08`..`DEF-18-10`):** Added bounded `OCR_TIMEOUT_SECONDS=30.0`, dynamic `get_settings()`, Windows-guarded PATH discovery fallback, EXIF orientation normalization (`exif_transpose`), empty-output grayscale+autocontrast `--psm 6` fallback, closed rendered PDF page images in `finally`, and permanent worker classification for limit/safety validation errors ([defect_register.md](./defect_register.md)).
- **Confirmed AI Integration & Validation Defects Fixed (`DEF-18-11`..`DEF-18-16`):** Compacted OpenAI-compatible schema prompts + unwrapped nested `{"fields": {...}}` responses + expanded inline Markdown fence parsing (`AIExtractionEngine` + `OpenAICompatibleProvider`), bounded input text (`AI_MAX_INPUT_CHARS=9000` with head+tail preservation and warning), blocked `SharedDomainValidator._pass_reconciled()` from promoting ungrounded `0.00` AI defaults, skipped institution banner lines + expanded `graduation_year` rules (`EducationExtractor`), added academic year/score selective AI gating (`HybridOrchestrator`), and reconciled grounded degree expansions (`EvidenceVerifier`).
- **Dependency Audits:** `pip-audit` isolated = **0 known vulnerabilities**; `npm audit --json` = **0 vulnerabilities**.
- **Backend & Frontend Regression Suites (2026-12-01 Post-Remediation):**
  - Backend: `.\.venv\Scripts\python.exe -m pytest -q` -> **`272 passed, 7 warnings in 65.33s`** (0 failed, 0 skipped; preserving prior Stage 18.11 baseline of `272 passed, 7 warnings in 62.22s`).
  - Frontend Unit Tests: `node --test tests/errorMessage.test.mjs` -> **`7 passed, 0 failed`** (`2` suites covering nested `error.message`, flat `message`, `detail` string/array, HTML fallback, direct `Error`, and `Blob` error decoding).
  - Frontend Production Build: `npm run build` (`vite v6.4.6`) -> **`dist/` built cleanly in 3.30s** (`1690` modules transformed, exit 0).
- **Frontend Production Build:** `npm run build` (`vite v6.4.6`) -> **`✓ built in 4.53s`**.
- **Database Schema & Hygiene:** `alembic current` = **`0008_phase16_exports (head)`**; residual eval/phase18/heldout user count = **`0`**.

---

## 5. Remaining Limitations & Pending Scope

1. **Browser Acceptance & Phase 18.12 Defect Remediation (`OBS-18-03`, `DEF-18-17`, `DEF-18-18` Resolved):** Initial Playwright MCP execution of `MAT-01`..`MAT-30` on `2026-11-30` yielded `28 PASS`, `2 FAIL` (`MAT-08` via `DEF-18-17`, `MAT-26` via `DEF-18-18`), `0 BLOCKED`, `0 NOT TESTED`. In Phase 18.12 (`2026-12-01`), both frontend root causes were fixed (`frontend/src/utils/errorMessage.js` across audited components/pages + `frontend/src/components/ui/Tabs.jsx` responsive scrollable accessible tablist & `min-w-0` grid tracks in `DocumentDetailsPage.jsx`) and re-verified via Playwright MCP across `320px`/`375px`/`390px`/`768px`/`1440px` (`30/30 PASS`, `0 FAIL` — see [phase18_browser_acceptance_report.md](./phase18_browser_acceptance_report.md) and [manual_acceptance_checklist.md](./manual_acceptance_checklist.md)).
2. **Heavily Skewed / Blurred OCR Captures (`EDGE-13`):** While `--psm 6` preprocessing recovered `98` chars instead of `0`, severe blur + `9°` skew still produces high WER (`0.9048`) without full geometric deskew.
3. **Default Env Flag Constraint:** `.env` retains `AI_EXTRACTION_ENABLED=False` default so deterministic/disabled tests remain isolated; .env.ollama holds the verified Ollama runtime variables.
4. **Academic Certificate Extraction Under Hybrid Mode:** Initially `0.5172` recall pre-Stage 18.11; improved cleanly to `0.7241` on `ACAD-01..06` via `DEF-18-14`..`DEF-18-16` (see Section 6.1). Non-standard `Issue Date:` labels without score cues and nested `grades` tables on held-out templates remain open observations (`OBS-18-05`, `OBS-18-08`).
5. **Phase Boundary & Closure Verdict (`PASS` — Phase 18 CLOSED):** Live OCR, live Ollama AI benchmarking, unseen held-out validation, backend/frontend regression suites (`272/272` pytest + `7/7` frontend error-extractor unit tests + Vite production build), and Playwright browser acceptance (`30/30 PASS`, `0 FAIL`) all pass with zero unresolved blocking defects; **Phase 18 is CLOSED**, changes remain uncommitted per constraint, and **Phase 19 has NOT been started**.

---

## 6. Final Quality Validation & Unseen Held-Out Benchmark (Stage 18.11)

Executed via [generate_heldout_dataset.py](../scripts/generate_heldout_dataset.py) and [run_heldout_validation.py](../scripts/run_heldout_validation.py) with ground truth frozen in [heldout_manifest.json](../ground_truth/heldout_manifest.json) prior to evaluation (`0` tuning against held-out fixtures). Full results stored in [heldout_evaluation.json](./heldout_evaluation.json) and [heldout_benchmark.csv](./heldout_benchmark.csv).

### 6.1 Post-Fix Development Verification & Reconciled Precision Audit (Tasks 1–2)

After fixing generic academic extraction, hybrid year/score gating, and compatible degree reconciliation (`DEF-18-14`..`DEF-18-16` in [defect_register.md](./defect_register.md)):

- **`ACAD-01..06` Normalized Recall:** Rose from `0.5172` -> **`0.7241`** (`exact_recall=0.6552`, `evidence_grounding_rate=1.0000`, `required_correctness=0.6667`, `ai_invoked=0/6` because resolved explicit fields satisfied deterministic checks).
- **50-Doc Dev Corpus Reconciled Audit (`denominator_reconciled=True`):**
  - `rule_based`: `emitted_total=344 = 185 TP + 15 GT_mismatch + 142 extra_grounded + 0 extra_unsupported + 2 nested`; `normalized_recall=0.9069` (up from `0.8676`), `strict_gt_precision=0.5409`, `unsupported_adjusted_precision=0.9250`, `evidence_grounding_rate=0.9913`, `required_correctness=0.8217`.
  - `hybrid`: `emitted_total=349 = 190 TP + 14 GT_mismatch + 140 extra_grounded + 3 extra_unsupported + 2 nested`; `normalized_recall=0.9314` (up from `0.8922`), `strict_gt_precision=0.5476`, `unsupported_adjusted_precision=0.9179`, `evidence_grounding_rate=0.9828`, `required_correctness=0.8605`, `ai_invoked=14/50`.

### 6.2 Frozen Held-Out 24-Primary Comparison (Tasks 3–4)

24 unseen primary documents (`3` per category × `8` categories, split `9` native PDF + `15` scanned/raster via live Tesseract `15/15 PASS`) evaluated end-to-end:

| Metric | Rule-Based | AI-Only (`qwen2.5:3b`) | Hybrid (Deterministic + Selective AI) |
|--------|------------|------------------------|---------------------------------------|
| **Strict GT Precision** | `0.6331` (`107 TP / 169`) | `0.6216` (`115 TP / 185`) | `0.6102` (`108 TP / 177`) |
| **Unsupported-Adjusted Precision** | **`0.9224`** (`0` unsupported) | `0.8394` (`18` unsupported) | `0.9000` (`2` unsupported) |
| **Evidence Grounding Rate** | **`1.0000`** (`0.0%` unsupported) | `0.8677` (`13.23%` unsupported) | **`0.9889`** (`1.11%` unsupported) |
| **Normalized / Exact Recall** | `0.8917` / `0.8083` (`107/120`) | **`0.9583`** / **`0.8833`** (`115/120`) | `0.9000` / `0.8250` (`108/120`) |
| **Strict / Unsupported-Adj F1** | `0.7405` / `0.9068` | **`0.7541`** / `0.8949` | `0.7273` / `0.9000` |
| **Required Completeness / Correctness** | `0.9667` / `0.8500` | **`1.0000`** / **`0.9333`** | **`1.0000`** / `0.8667` |
| **Nested Records / Sensitive Masking** | `6/8` / **`6/6`** | **`8/8`** / **`6/6`** | `6/8` / **`6/6`** |
| **Field / Document Review Rate** | **`0.0%`** / **`0.0%`** | `13.23%` / `62.5%` | `1.11%` / **`4.17%`** |
| **AI Invocations / Tokens (`prompt` / `comp`)** | `0` (`0` / `0`) | `24/24` (`13,967` / `3,359`) | **`5/24`** (`2,422` / `341`, `-82.7%` prompt) |
| **Pipeline Latency (`mean / median / p95 ms`)** | `2.01 / 1.06 / 3.36` | `3,766.07 / 3,509.24 / 5,089.56` | **`655.99 / 1.61 / 2,491.81`** |
| **Model Inference Latency (`mean / median / p95 ms`)** | — | `3,764.59 / 3,508.14 / 5,087.01` | `3,137.83 / 2,491.43 / 3,432.79` (`5` calls) |

*Per-Category Highlights & Held-Out Gaps:*
- **Resumes:** Hybrid improved normalized recall `0.7647 -> 0.8235` and required correctness `0.5556 -> 0.6667` (`AI-only`: `1.0000` recall, `19.57%` unsupported rate).
- **Academic Certificates:** Rule-Based & Hybrid achieved `0.8125` normalized recall (`1.0000` grounding, `0/2` nested `grades`, `0.6667` required correctness) vs AI-only `0.8750` recall (`2/2` nested `grades`, `0.8889` required correctness).
- **Invoices / Receipts / Identity / Bank / Legal:** `0.90–1.00` normalized recall and `0.89–1.00` required correctness across Rule-Based & Hybrid (`1.0000` evidence grounding).

### 6.3 Held-Out Edge Cases & Context Truncation Study (Task 5)

| Fixture | Modality / Scenario | Key Measured Outcome Across Modes |
|---------|---------------------|-----------------------------------|
| **`HO-EDGE-01`** | `11,760`-char 3-page native PDF (`AI_MAX_INPUT_CHARS=9000`) | `AI-only` & `Hybrid` emitted explicit truncation warning (`11760 -> 9000` chars). `AI-only` lost middle-section `due_date=false` & `tax_amount=false` and failed financial reconciliation (`5` unvalidated fields). `Hybrid` recovered `due_date=true` & `tax_amount=true` from full deterministic text (`unvalidated_fields=[]`). All 3 modes missed `subtotal` & `total_amount` on this noisy padded layout. |
| **`HO-EDGE-02`** | Prompt-injection native PDF | **`AI-only` exhibited `injection_leaked=true` & `vendor_name=false`**. `Rule-Based` & `Hybrid` both resisted injection cleanly (`injection_leaked=false`, `vendor_name=true`). |
| **`HO-EDGE-03`** | Tilted/compressed JPEG receipt | Live OCR recovered `108` chars (`CER=0.0094`); all 3 modes matched `merchant_name`, `transaction_date`, `total_amount` (`3/3`). |
| **`HO-EDGE-04`** | 2-page scanned PDF bank statement | Live OCR `pymupdf+tesseract` (`CER=0.0`, `WER=0.0`); all 3 modes matched all `6/6` expected fields & masked `account_number`. |
| **`HO-EDGE-05`** | Multi-party legal contract PDF | All 3 modes matched `legal_document_type` & `effective_date` (`2/2`); `AI-only` flagged unvalidated extra `contract_value`. |
| **`HO-EDGE-06`** | Sparse PNG academic grade card | Rule-Based & Hybrid matched `4/5` (`qualification=false`, `ai_invoked=false` because Rule-Based emitted a mismatched non-empty string); `AI-only` matched `5/5`. |

### 6.4 `.env.ollama` Activation & Recommended Mode Policy (Task 6)

- **Git Hygiene:** `.gitignore` updated to ignore `.env.*` while preserving `!.env.example` (`git check-ignore -v` verified).
- **Live API + Worker Activation:** Loading `.env.ollama` cleanly activated `AI_EXTRACTION_ENABLED=true`, `AI_PROVIDER=ollama`, `AI_MODEL=qwen2.5:3b`, `AI_DEFAULT_MODE=hybrid`; `POST /api/v1/documents/{id}/jobs` (`202 Accepted`) + `WorkerRunner` completed `succeeded` (`executed_mode="hybrid"`, `12` fields).
- **Recommended Default Extraction Mode:** **`hybrid`** (with `AI_MAX_INPUT_CHARS=9000` and `rule_based` safe fallback), because it retains `98.89%` evidence grounding, resists `HO-EDGE-02` prompt injection, protects long-document middle sections against `AI_MAX_INPUT_CHARS` head/tail loss (`HO-EDGE-01`), cuts prompt tokens by `82.7%`, and reduces doc review noise from `62.5%` (`AI-only`) to `4.17%`. Use **`rule_based`** for ultra-low-latency/no-LLM workloads and explicit **`ai`** only when human review tolerates ~`13%` ungrounded values.
