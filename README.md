# Intelligent Document Processing (IDP) Platform

**An end-to-end, local-first Intelligent Document Processing workspace for PDF/image ingestion, OCR, multi-class document classification, grounded hybrid extraction, human-in-the-loop review, and audit-ready export.**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=111)
![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

---

## Problem Statement & Overview

Back-office document workflows often break down between brittle regex scripts (which miss layout variations) and ungrounded LLM extraction pipelines (which introduce latency spikes, token overhead, and fabricated values).

The **Intelligent Document Processing (IDP) Platform** resolves that trade-off with a deterministic-first, confidence-gated **Hybrid Engine** paired with a **Modern Archival Workspace**:

1. **Ingest & Validate**: Accepts multi-page PDFs and scanned images (`PDF`, `PNG`, `JPG`, `JPEG`, `TIFF`) with MIME/magic-byte validation, SHA-256 deduplication, and isolated per-document storage.
2. **Dual-Path Text Extraction**: Extracts native embedded text cleanly via **PyMuPDF**, or renders rasterized pages for **Tesseract OCR** (`eng`, `osd`) when scanned inputs are detected.
3. **Rule-Based & AI Classification**: Classifies documents into `8` categories (`invoice`, `receipt`, `bank_statement`, `contract`, `resume`, `academic_transcript`, `id_document`, `other`) with automatic OCR keyword fallbacks.
4. **Grounded Hybrid Extraction**: Runs fast deterministic field extractors first (`1.61 ms` median on held-out sets) and selectively triggers a local **Ollama (`qwen2.5:3b`)** fallback only on low-confidence or complex cases — enforcing source-text grounding, field normalization, and PII masking (`id_number`, `account_number`, `routing_number`).
5. **DB-Leased Async Worker**: Processes uploads reliably through a 6-stage state-machine (`processing_jobs` / `processing_job_stages`) with heartbeats, bounded retries, and non-destructive reprocess snapshots.
6. **Human-in-the-Loop Archival Workspace**: Side-by-side split-pane document preview and field editing, classification override, approval/rejection routing, full-text search, analytics, and multi-format exports (`CSV`, `JSON`, `XLSX`, `PDF`).

---

## Workspace Preview

| Archival Login | Operational Dashboard & KPI Ledger |
| :---: | :---: |
| ![Archival Login](docs/screenshots/01-login.png) | ![Operational Dashboard](docs/screenshots/02-dashboard.png) |

| Split-Pane Document Review | Analytics & Grounding Insights | Mobile Archival Ledger |
| :---: | :---: | :---: |
| ![Split-Pane Document Review](docs/screenshots/06-document-review.png) | ![Analytics Dashboard](docs/screenshots/08-analytics.png) | ![Mobile Documents View](docs/screenshots/10-mobile-documents.png) |

Additional UI captures covering upload, live pipeline stages, filtered search, workflow queues, export modal, and mobile split review are available in [docs/screenshots/](docs/screenshots/) and walked through in [docs/DEMO.md](docs/DEMO.md).

---

## Architecture Overview

```
  Browser (React 18 / Concept 4 Archival UI)
        │  HTTP (127.0.0.1:5173) ──► Nginx SPA + /api/* Reverse Proxy
        ▼
  FastAPI API Service (127.0.0.1:8000)
        ├── Auth & RBAC (JWT HS256, rate limits, ownership isolation)
        ├── Document & Review Endpoints (51 HTTP routes)
        ├── Analytics & Streaming Exports (CSV / JSON / XLSX / PDF)
        └── Local File Storage (SHA-256 deduplicated document binaries)
        │
        ▼
  MySQL 8.0 (13 relational tables + DB-leased job queue)
        ▲
        │  Lease / Heartbeat / Stage Checkpoints
  Async Worker Runner (Python 3.11)
        ├── PyMuPDF (native PDF) / Tesseract OCR 5.5 (scanned PDF & images)
        ├── Rule-Based Extractor ──► Grounding & PII Masking Gate
        └── Optional Local Ollama (qwen2.5:3b) Hybrid Fallback (only when triggered)
```

Detailed Mermaid architecture diagrams are maintained in `docs/architecture/`:
- [System Architecture](docs/architecture/system-architecture.md)
- [6-Stage Processing Pipeline](docs/architecture/processing-pipeline.md)
- [Hybrid AI & Grounding Flow](docs/architecture/hybrid-ai-flow.md)
- [Job Lifecycle & Worker Leases](docs/architecture/job-lifecycle.md)
- [Human Review & Approval Workflow](docs/architecture/human-review-workflow.md)
- [Docker Compose Topology](docs/architecture/docker-topology.md)
- [Database Entity-Relationship Schema](docs/architecture/database-er.md)

---

## Technology Stack

| Layer | Technology | Notes |
| :--- | :--- | :--- |
| **API & Backend** | Python `3.11`, FastAPI, SQLAlchemy, Alembic | 51 HTTP routes, JWT auth, structured errors, rate limiting |
| **Database** | MySQL `8.0.40` (`pymysql`) | 13 tables including search index, export audit, job stage tracking |
| **Document Parsing & OCR** | PyMuPDF `1.25.1`, Tesseract OCR `5.5.3`, Pillow `13.0.0` | Native PDF text + multi-page OCR rendering |
| **Hybrid AI (Optional)** | Ollama (`qwen2.5:3b`) | Local HTTP inference with SSRF-guarded endpoints & grounding checks |
| **Frontend** | React `18.3`, Vite `6.4`, Tailwind CSS `3.4`, React Router `7.18` | Concept 4 Modern Archival Workspace, bundled `Fira Sans` & `Fira Code` |
| **Container Runtime** | Docker Compose + Nginx | Non-root `idpuser` backend/worker, loopback-bound ports (`127.0.0.1`) |

---

## Quick Start

For full environment prerequisites, `.env` templates, MySQL setup, and backup/restore commands, see [DEPLOYMENT.md](DEPLOYMENT.md).

### Option A — Docker Compose (Recommended)

Docker binds the frontend to `http://127.0.0.1:5173` and backend API to `http://127.0.0.1:8000`. All stack data is persisted in named Docker volumes (`idp_docker_mysql_data`, `idp_docker_document_storage`).

```powershell
# 1. Start core stack (MySQL + Alembic migration + API + Worker + Nginx UI)
.\start.ps1 -Mode docker -Build

# 2. Or start with host Ollama Hybrid AI integration enabled
.\start.ps1 -Mode docker -AI -Build

# 3. Check container health & endpoints
.\status.ps1 -Mode docker

# 4. Stop stack cleanly (preserves database and uploaded documents)
.\stop.ps1 -Mode docker
```

### Option B — Native Windows Development

Requires Python `3.11+` (`backend/.venv`), Node.js `20+`, local MySQL `8.0`, and Tesseract OCR installed on the host.

```powershell
# Start MySQL check, backend API (8000), worker, and Vite UI (5173)
.\start.ps1

# Start with local Ollama hybrid fallback enabled
.\start.ps1 -AI

# Inspect health, restart, or shut down cleanly
.\status.ps1
.\restart.ps1
.\stop.ps1
```

### Optional Ollama Setup (`qwen2.5:3b`)

```powershell
ollama pull qwen2.5:3b
```

Verify health endpoints once running:
- Application UI: `http://127.0.0.1:5173`
- API Health: `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/api/v1/system/health` (or `http://127.0.0.1:5173/api/v1/system/health` in Docker Compose via Nginx proxy)
- Swagger UI: `http://127.0.0.1:8000/docs` *(enabled only when `DEBUG=True`)*

---

## Evaluation Highlights

All metrics below are measured on isolated synthetic development and frozen held-out fixtures documented in `evaluation/results/phase18_report.md` and [docs/BENCHMARKS.md](docs/BENCHMARKS.md) (not external third-party benchmarks).

| Evaluation Suite | Scope | Key Measured Result |
| :--- | :--- | :--- |
| **Native PDF Text Extraction** | `26` synthetic dev docs (`PyMuPDF 1.25.1`) | `26/26 (100% PASS)`, mean CER `0.0331`, mean WER `0.0508`, median `1.68 ms` |
| **Live OCR Extraction** | `24` synthetic dev docs (`Tesseract 5.5.3`) | `24/24 (100% PASS)`, mean CER `0.0001`, mean WER `0.0009`, median `335.84 ms` |
| **End-to-End Classification** | `50` dev docs across `8` classes | `49/50 (0.9800)` accuracy (`26/26` native, `23/24` OCR), macro-F1 `0.9803` |
| **Held-Out Hybrid vs. AI-Only** | `24` unseen held-out docs (`120` expected fields) | **Hybrid:** `0.9000` NormRecall, `0.9889` grounding, `4.17%` review rate, `5/24` AI calls, `2,422` prompt tokens (`-82.7%` vs. AI-Only's `13,967`), `1.61 ms` median (`655.99 ms` mean), `6/6` PII masking |
| **Docker Stack Footprint** | Live Docker Compose measurement | `~636 MiB` total RAM (`mysql` `416.4 MiB`, `api` `107.2 MiB`, `worker` `96.09 MiB`, `frontend` `16.61 MiB`) |

---

## Verification & Testing Commands

```powershell
# Backend unit & integration test suite (274 tests against configured MySQL test DB)
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q

# Frontend unit tests & production Vite bundle
Set-Location ..\frontend
node --test tests/errorMessage.test.mjs
npm run build
```

---

## Documentation Index

| Document | Purpose |
| :--- | :--- |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Native Windows & Docker Compose operations, env configuration, backup/restore |
| [docs/API.md](docs/API.md) | Complete reference for all 51 HTTP routes, schemas, status transitions, rate limits |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | Full OCR/CER/WER, classification, Rule vs AI-Only vs Hybrid comparisons |
| [docs/DEMO.md](docs/DEMO.md) | 60-second executive walkthrough & 5-minute full demonstration script |
| [docs/PORTFOLIO.md](docs/PORTFOLIO.md) | Engineering summary, trade-offs, resume bullets, interview deep-dives |
| [docs/SECURITY.md](docs/SECURITY.md) | Authentication, SSRF/PII/prompt-injection guardrails, residual risks |
| [CHANGELOG.md](CHANGELOG.md) | `v1.0.0` release changelog, milestones, known defects, license notes |

---

## Known Limitations, License Notice & Future Scope

- **Open Extraction Edge Case (`DEF-EXT-INV-ADDRESS`)**: Deterministic invoice party-block parsing in `backend/app/processors/extraction/invoice_extractor.py` (`_extract_party_block`) can misread adjacent metadata lines (e.g., capturing `customer_address = "Currency: USD"` on `invoice_01_standard.pdf`). Tracked intentionally as an open defect outside Phase 20 scope.
- **No Cloud Storage or Multi-Tenant Admin UI**: Document binaries store locally/Docker-volume side; RBAC supports authenticated user ownership plus `admin` system diagnostics, without organization-level multi-tenancy or S3/GCS adapters.
- **Synthetic Benchmark Scope**: Accuracy and latency numbers reflect synthetic development/held-out fixtures rather than customer production corpora.
- **License Status**: This repository currently ships **without a root `LICENSE` file**. Note that `pymupdf==1.25.1` is distributed under **GNU AGPL-3.0**, which imposes copyleft source-disclosure requirements for hosted/networked services unless replaced (e.g., `pypdf`/`pdfium`) or covered by a commercial Artifex license. Bundled fonts (`Fira Sans`, `Fira Code`) carry **SIL OFL-1.1** (`frontend/src/assets/fonts/LICENSES.txt`). See [CHANGELOG.md](CHANGELOG.md) for the full dependency license summary.
- **Future Scope**: Swappable PDF parser backend for permissive licensing, webhook/event-bus output connectors, batched ingestion APIs, and table/line-item grid extraction.
