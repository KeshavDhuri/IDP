# Demonstration & Walkthrough Guide

Step-by-step reproducible demonstration using synthetic fixtures under `evaluation/dataset/`.

---

## Prerequisites

Start the platform in **Docker Compose** (or Native Windows) mode with live local AI enabled:

```powershell
# Ensure host Ollama has qwen2.5:3b pulled:
ollama list

# Launch Docker Compose stack (builds if needed, starts MySQL + migrate + API + Worker + UI)
.\start.ps1 -Mode docker -AI -Build -NoBrowser
.\status.ps1 -Mode docker
```

Open `http://127.0.0.1:5173`.

---

## 60-Second Executive Demo

1. **Authenticate (`Login`):** Register or sign in on the Concept 4 split-screen login page.
2. **Ingest Multi-Format Documents (`Upload`):** Select **`Hybrid`** mode and upload `evaluation/dataset/invoices/invoice_01_standard.pdf` plus `evaluation/dataset/receipts/receipt_03_pharmacy.png`.
3. **Observe Asynchronous Pipeline & Review Split Pane (`Document Review`):**
   - Native PDF extracts deterministically in milliseconds (`pymupdf`, `0` AI tokens spent).
   - Scanned PNG runs live Tesseract OCR (`tesseract`) and automatically routes to `Manual Review` (`Awaiting Review`) because classification/field confidence falls below `70%`.
   - Side-by-side workspace displays the verified source PDF canvas alongside typed extracted fields and nested `Line Items` tables.
4. **Human Oversight & Safe Export (`Exports`):** Edit `Payment Terms` -> `Net 45` (`Human Edited` badge), click `Approve Workflow`, and export `.xlsx` or `.csv` showing sanitized/masked values and audit history.

---

## 5-Minute Full Technical Walkthrough

### Step 1 — Repository & Security Baseline (`0:00 – 0:45`)
- Show `Login` screen and `Settings` diagnostics (`MySQL 8.0`, `PyMuPDF`, `TESSERACT`, `Confidence Threshold 70%`, `ollama`).
- Note `.env` keeps `AI_EXTRACTION_ENABLED=False` by default, while `AI` opt-in enforces loopback/trusted-host SSRF guards (`AI_ALLOW_EXTERNAL_PROVIDERS=False`).

### Step 2 — Negative Edge Validation (`0:45 – 1:30`)
- On `/upload`, drop a non-PDF/PNG/JPEG file (or spoofed header `.png` fixture such as `evaluation/dataset/edge_cases/edge_05_misleading_ext.png`) to show structured magic-byte validation (`File signature mismatch`) returning clean HTTP `400` JSON errors via `extractApiErrorMessage`.
- Optionally upload `evaluation/dataset/edge_cases/edge_06_excess_pages_110.pdf` to show durable background failure (`PDF page count (110) exceeds maximum allowed limit (100)`) without crashing `app.worker`.

### Step 3 — Mixed-Modality Batch & Queue Routing (`1:30 – 2:30`)
- Upload clean synthetic fixtures in `Hybrid` mode:
  - `evaluation/dataset/invoices/invoice_01_standard.pdf` (Native PDF -> `Invoice Processing`)
  - `evaluation/dataset/receipts/receipt_03_pharmacy.png` (Tesseract OCR -> `Manual Review`)
  - `evaluation/dataset/identity_documents/id_01_national_specimen.pdf` (`Identity Verification`, sensitive `**********0001` masking)
  - `evaluation/dataset/edge_cases/edge_08_prompt_injection.pdf` (Prompt-injection defense keeps real `vendor_name`)
- Open `/processing` (`Queue`) to inspect real-time 6-stage job progress, worker attempt tracking, and categorized workflow queues.

### Step 4 — Human Review & Reprocess Protection (`2:30 – 3:45`)
- Open `invoice_01_standard.pdf` in `/documents/:id`:
  - Demonstrate independent left-pane tabs (`Document Canvas`, `Raw OCR Text`, `Pipeline & Specs`) and right-pane structured fields (`Line Items` table).
  - Edit `total_amount` to `"not-a-number"` to trigger domain validation feedback, then save a valid amount (`Human Edited` badge).
  - Override classification in `Human Oversight` (`Manually Reviewed`) and click `Approve Workflow` (observe timestamped `Workflow Audit History`).
  - Trigger **`Run Unified Job`** (reprocess): verify human-edited fields and manual classification remain preserved across background re-extraction (`PROTECTED_HUMAN_STATUSES`).

### Step 5 — Search, Analytics & Formula-Safe Exports (`3:45 – 5:00`)
- On `/documents`, search `"Summit"` to display highlighted `search_match` field snippets.
- Upload/select `evaluation/dataset/edge_cases/edge_09_formula_injection.pdf`, click `Export`, download `.csv` and `.xlsx`, and point out formula neutralization (`'=cmd|...`) and omitted `raw_text`/storage paths.
- Open `/analytics` to review OCR vs. Native PDF usage, queue bottlenecks, validation failures, and `Export CSV` / `Export PDF` operational reports.

---

## Cleanup After Demo

Remove only your disposable demo files via the UI (`Action Menu` -> `Delete Permanently`) and stop services cleanly without deleting named volumes:

```powershell
.\stop.ps1 -Mode docker
```

---

## Visual Walkthrough Gallery

| Stage | Screenshot |
| :--- | :--- |
| Upload Workspace | ![Upload Page](screenshots/03-upload.png) |
| Live Async Queue & Pipeline Stages | ![Processing Queue](screenshots/04-processing.png) |
| Filtered Search & Highlight Snippets | ![Documents Search](screenshots/05-documents-search.png) |
| Categorized Human Review Queues | ![Workflow Queues](screenshots/07-workflows.png) |
| Multi-Format Export Modal | ![Export Modal](screenshots/09-exports-modal.png) |
| Mobile Split-Tab Document Review (`390x844`) | ![Mobile Review](screenshots/11-mobile-review.png) |

