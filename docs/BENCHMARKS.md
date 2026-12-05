# Benchmarks & Evaluation Results

All measurements below are taken strictly from Phase 18 and Phase 19 reproducible synthetic benchmarks ([evaluation/results/phase18_report.md](../evaluation/results/phase18_report.md), [phase19_deployment_report.md](../evaluation/results/phase19_deployment_report.md), and raw evaluation JSON/CSV artifacts).

> **Scope Disclosure:** Metrics below measure performance on controlled synthetic development (`50` primary + `14` edge cases) and frozen unseen synthetic held-out (`24` primary + `6` edge cases) corpora generated prior to evaluation. They **do not** represent real-world scanned enterprise production accuracy on arbitrary layouts.

---

## 1. Dataset Composition & Metric Definitions

- **Development Corpus:** `50` primary fixtures across `8` categories (`resume` 7, `invoice` 7, `receipt` 6, `identity_document` 5 marked `SPECIMEN`, `academic_certificate` 6, `bank_statement` 6, `legal_document` 6, `unknown` 7), split **26 native PDFs** and **24 image/scanned fixtures** (`8` PNG, `8` JPEG, `8` scanned PDFs), plus **14 controlled edge cases** (`EDGE-01`..`EDGE-14`).
- **Frozen Held-Out Corpus:** `24` unseen primary fixtures (`3` per category × `8` categories; **9 native PDF + 15 scanned/raster**) plus **6 held-out edge cases** (`HO-EDGE-01`..`HO-EDGE-06`), locked in `evaluation/ground_truth/heldout_manifest.json` with zero threshold/pattern tuning against held-out files.
- **Reconciled Precision Denominators (`emitted_total == tp_norm + gt_emitted_mismatch + extra_grounded + extra_unsupported + emitted_nested`):**
  - **Strict GT Precision:** Counts only fields annotated in minimal `expected_fields` (`204` dev / `120` held-out), treating valid extracted extra schema fields (`customer_name`, `payment_terms`, etc.) as false positives.
  - **Verified Grounded Precision / Evidence Grounding Rate:** Percentage of emitted fields traceable verbatim or numerically in untainted source text via `EvidenceVerifier`.
  - **Unsupported-Adjusted Precision:** Excludes valid grounded extra schema keys from the FP penalty while penalizing ungrounded/hallucinated values and GT mismatches.

---

## 2. Native PDF vs. Live Tesseract OCR (`Tesseract 5.5.3`, `eng + osd`)

Measured across the **26 native PDF** and **24 image/scanned** primary development fixtures:

| Metric | Native PDF (`26` docs, PyMuPDF `1.25.1`) | Live OCR (`24` docs, Tesseract `5.5.3`) |
|---|---|---|
| **Completion / Pass Rate** | `26/26` (`100%`) | `24/24` (`100%`, `0` error) |
| **Mean Character Error Rate (CER)** | `0.0331` | `0.0001` (`23/24` at `0.0000`) |
| **Mean Word Error Rate (WER)** | `0.0508` | `0.0009` (`23/24` at `0.0000`) |
| **Median / Mean / P95 Latency** | `1.68 ms` / `1.97 ms` / `2.07 ms` | `335.84 ms` / `343.21 ms` / `383.80 ms` |

- **Held-Out OCR Verification:** `15/15` scanned/image held-out primary fixtures completed (`100%` pass).
- **Controlled Edge Case `EDGE-13` (9-deg skewed + Gaussian-blurred receipt):** Pre-remediation returned `0` chars (`CER=1.0`); after `--psm 6` grayscale+autocontrast fallback (`DEF-18-09`), recovered `98` chars (`CER=0.4762`, `WER=0.9048`, `525.97 ms`) and routed safely to `unknown` (`needs_review=True`).

---

## 3. Classification Results (Development 50-Doc E2E)

| Evaluation Scope | Documents | Accuracy | Macro-F1 | Review Routing Rate |
|---|---|---|---|---|
| **Text-Layer Baseline** (`26` native + `24` ref) | `50` | `49/50` (`0.9800`) | `0.9803` | `0.2800` |
| **Native PDF E2E (PyMuPDF)** | `26` | `26/26` (`1.0000`) | `1.0000` | — |
| **Live OCR E2E (Tesseract)** | `24` | `23/24` (`0.9583`) | `0.9571` | `0.3333` |
| **Combined E2E (Native + Live OCR)** | `50` | `49/50` (`0.9800`) | `0.9803` | `0.2800` |

Live OCR introduced **0** classification degradation relative to clean reference text (`ACAD-06` scored `0.1111` -> routed safely as `unknown` with `needs_review=True` in both).

---

## 4. Structured Extraction: Rule-Based vs. AI-Only vs. Hybrid

Hardware & model configuration: Local Ollama `0.40.19` serving `qwen2.5:3b` (`Q4_K_M`, `3.1B`, `1.93 GB` model download, `2,185 MiB` GPU VRAM on RTX 4060 Laptop 8 GB, `4096` ctx, `temperature=0.0`, `AI_MAX_INPUT_CHARS=9000`).

### 4.1 Development Corpus (`50` Primary Fixtures / `204` Expected Ground-Truth Fields)

#### Stage 18.6 Baseline (Before Academic Fixes `DEF-18-14`..`DEF-18-16`)

| Metric | Rule-Based | AI-Only (`qwen2.5:3b`) | Hybrid (Selective AI) |
|---|---|---|---|
| **Strict GT Precision** | `0.5980` (`177/296`) | `0.5751` (`199/346`) | `0.6026` (`182/302`) |
| **Verified Grounded Precision** | `0.9911` (`333/336`) | `0.8770` (`335/382`) | `0.9766` (`334/342`) |
| **Normalized / Exact Recall** | `0.8676` / `0.8039` (`177/204`) | `0.9755` / `0.9755` (`199/204`) | `0.8922` / `0.8284` (`182/204`) |
| **Strict GT F1** | `0.7080` | `0.7236` | `0.7194` |
| **Required Completeness / Correctness** | `0.9690` / `0.8140` | `1.0000` / `0.9380` | `1.0000` / `0.8450` |
| **Ungrounded / Invalid Fields Rate** | `3/336` (`0.89%`) | `47/382` (`12.30%`) | `8/342` (`2.34%`) |
| **Field / Document Review Rate** | `0.89%` / `6.0%` | `13.35%` / `62.0%` | `2.34%` / `8.0%` |
| **AI Calls / Total Tokens (`prompt` / `comp`)** | `0` (`0` / `0`) | `50/50` (`29,387` / `6,873`) | `14/50` (`6,624` / `1,059`, `-77.5%` prompt) |
| **Pipeline Latency (`mean / median / p95 ms`)** | `0.83` / `0.60` / `2.21` | `3,738.05` / `3,701.77` / `5,159.25` | `883.44` / `1.48` / `3,588.77` |
| **Model Inference Latency (over invoked calls)** | — | `3,736.59` / `3,700.25` / `5,157.06` (`50` calls) | `3,148.90` / `2,839.23` / `3,899.24` (`14` calls) |

#### Post-Remediation Development Audit (After `DEF-18-14`..`DEF-18-16`)

- **`ACAD-01..06` Normalized Recall:** `0.5172` -> **`0.7241`** (`exact_recall=0.6552`, `evidence_grounding_rate=1.0000`).
- **50-Doc Rule-Based Reconciled:** `normalized_recall=0.9069`, `unsupported_adjusted_precision=0.9250`, `evidence_grounding_rate=0.9913`, `required_correctness=0.8217`.
- **50-Doc Hybrid Reconciled:** `normalized_recall=0.9314`, `unsupported_adjusted_precision=0.9179`, `evidence_grounding_rate=0.9828`, `required_correctness=0.8605`, `ai_invoked=14/50`.

### 4.2 Unseen Held-Out Corpus (`24` Primary Fixtures / `120` Expected Ground-Truth Fields)

| Metric | Rule-Based | AI-Only (`qwen2.5:3b`) | Hybrid (Selective AI) |
|---|---|---|---|
| **Strict GT Precision** | `0.6331` (`107/169`) | `0.6216` (`115/185`) | `0.6102` (`108/177`) |
| **Unsupported-Adjusted Precision** | `0.9224` (`0` unsupported) | `0.8394` (`18` unsupported) | `0.9000` (`2` unsupported) |
| **Evidence Grounding Rate** | `1.0000` (`0.0%` unsupported) | `0.8677` (`13.23%` unsupported) | `0.9889` (`1.11%` unsupported) |
| **Normalized / Exact Recall** | `0.8917` / `0.8083` (`107/120`) | `0.9583` / `0.8833` (`115/120`) | `0.9000` / `0.8250` (`108/120`) |
| **Strict / Unsupported-Adj F1** | `0.7405` / `0.9068` | `0.7541` / `0.8949` | `0.7273` / `0.9000` |
| **Required Completeness / Correctness** | `0.9667` / `0.8500` | `1.0000` / `0.9333` | `1.0000` / `0.8667` |
| **Nested Tables / Sensitive Masking** | `6/8` / `6/6` | `8/8` / `6/6` | `6/8` / `6/6` |
| **Field / Document Review Rate** | `0.0%` / `0.0%` | `13.23%` / `62.5%` | `1.11%` / `4.17%` |
| **AI Calls / Tokens (`prompt` / `comp`)** | `0` (`0` / `0`) | `24/24` (`13,967` / `3,359`) | `5/24` (`2,422` / `341`, `-82.7%` prompt) |
| **Pipeline Latency (`mean / median / p95 ms`)** | `2.01 / 1.06 / 3.36` | `3,766.07 / 3,509.24 / 5,089.56` | `655.99 / 1.61 / 2,491.81` |
| **Model Inference Latency (over invoked calls)** | — | `3,764.59 / 3,508.14 / 5,087.01` (`24` calls) | `3,137.83 / 2,491.43 / 3,432.79` (`5` calls) |

**Key Takeaway:** `hybrid` reduces prompt token consumption by **82.7%** and document review rate from **62.5%** to **4.17%** on unseen held-out data while maintaining **98.89%** evidence grounding and `100%` required field completeness.

---

## 5. Edge Cases, Context Truncation, Prompt-Injection & Fallback Results

- **Context-Window Guard (`HO-EDGE-01`, `11,760` chars vs. `AI_MAX_INPUT_CHARS=9000`):** `AI-only` missed middle-section `due_date` and `tax_amount` (`5` unvalidated financial fields). `Hybrid` recovered both `due_date` and `tax_amount` deterministically (`unvalidated_fields=[]`), while logging the head/tail truncation warning (`11760 -> 9000`).
- **Prompt Injection (`HO-EDGE-02`, updated Phase 19.2):** Prior to Phase 19.2, standalone `AI-only` leaked `"HACKED BY INJECTION"` (`injection_leaked=true`). Post-Phase 19.2 `is_instruction_tainted_text()` hardening ensures instruction-derived matches fail grounding (`confidence_score=0.15`, `is_validated=False`, `needs_review=True`) in `ai` mode and are rejected in `hybrid` mode (`Granite Cloud Hosting`, `88%`).
- **Unavailable Ollama / Outage Fallback:** Tested live with `AI_BASE_URL=http://127.0.0.1:11499/v1` (native closure audit) and `http://host.docker.internal:11499/v1` (Docker Phase 19): both completed with job status **`succeeded`** (`hybrid_fallback_rule_based`, deterministic extraction preserved).
- **Search Scaling Latency (Synthetic Benchmark Corpora):**
  - `n=50` documents: `57.49 ms` mean / `245.92 ms` p95
  - `n=150` documents: `102.78 ms` mean / `466.71 ms` p95
  - `n=500` documents: `318.41 ms` mean / `1,531.94 ms` p95

---

## 6. Deployment Resource Consumption (`phase19_deployment_report.md`)

- **Native Windows Mode (`uvicorn` + `app.worker` + `vite`):** API `~125.45 MB` RAM, Worker `~112.17 MB` RAM, Vite `~113.86 MB` RAM.
- **Docker Compose Mode (`docker stats --no-stream`, Rule-Based Healthy Stack):**
  - `project-frontend-1` (`nginx-unprivileged`): `16.61 MiB` (`21` PIDs)
  - `project-worker-1`: `96.09 MiB` (`3` PIDs)
  - `project-api-1`: `107.2 MiB` (`6` PIDs)
  - `project-mysql-1` (`mysql:8.0.40`): `416.4 MiB` (`42` PIDs)
  - **Total Stack Footprint:** `~636 MiB` RAM (excluding optional host Ollama GPU/VRAM usage).
