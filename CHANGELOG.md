# Changelog

All notable changes and release preparation milestones for the **Intelligent Document Processing (IDP) Platform** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project targets [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.0.0] — 2026-12-06

### Added

#### Core Platform & Ingestion (Phases 1–7, 13, 19)
- **FastAPI Backend (`51` HTTP routes)**: JWT HS256 authentication, per-route rate limiting, health & system diagnostics (`/health`, `/status`, `/api/v1/system/*`), structured JSON error responses, and correlation request IDs.
- **MySQL 8.0 Schema (`13` relational tables)**: Managed via SQLAlchemy ORM and Alembic migrations covering users, documents, extractions, fields, processing logs, classifications, workflows, workflow history, DB-leased async jobs & stage checkpoints, full-text search index, storage cleanup tasks, and export history.
- **Multi-Format Upload & Deduplication**: Supports `PDF`, `PNG`, `JPG`, `JPEG`, and `TIFF` up to configured limits with MIME/magic-byte validation and SHA-256 checksum deduplication.
- **Dual-Path Text Extraction & OCR**: Native embedded PDF extraction using **PyMuPDF (`1.25.1`)** paired with **Tesseract OCR (`5.5.3`)** raster fallback (`eng`, `osd`) for scanned PDFs and image uploads.

#### Classification, Hybrid AI & Async Worker (Phases 8–12, 16–17)
- **8-Class Document Classifier**: Supports `invoice`, `receipt`, `bank_statement`, `contract`, `resume`, `academic_transcript`, `id_document`, and `other` with rule-based signals and OCR keyword fallbacks.
- **Confidence-Gated Hybrid AI Engine**: Executes fast deterministic extraction first (`1.61 ms` median held-out latency) and invokes local **Ollama (`qwen2.5:3b`)** only on low-confidence or trigger conditions — reducing prompt token usage by `82.7%` vs. AI-only (`2,422` vs. `13,967` tokens on the 24-doc held-out benchmark) while achieving `0.9889` source grounding.
- **DB-Leased Async Worker Runner**: Polls `processing_jobs` with lease expiration, heartbeat renewal, bounded retry scheduling, cancellation support, and 6-stage progress checkpoints (`document_validation`, `text_extraction`, `layout_analysis`, `classification`, `structured_extraction`, `workflow_routing`).
- **Non-Destructive Reprocess Snapshots**: Preserves prior classification, extraction, and human-edited review fields cleanly across document reprocessing runs.

#### Human Review, Exports & Concept 4 UI (Phases 11, 14–15, Pre-Phase 20 UI Redesign)
- **Modern Archival Workspace (Concept 4 UI)**: Responsive React `18.3` + Tailwind CSS interface featuring editorial typography (`Fira Sans` and `Fira Code` bundled locally), light-first + dark themes, integrated dashboard KPI ledger, archival document repository, persistent split-pane review workspace, and pipeline stepper inspection.
- **Human-in-the-Loop Controls**: Field editing with audit provenance, classification override, workflow approval/rejection routing, archive/restore soft-states, and processing log inspection.
- **Multi-Format Reporting & Search**: Full-text search indexing plus `CSV`, `JSON`, `XLSX`, and `PDF` exports with export audit history (`export_history`).
- **Deployment Tooling**: Native Windows PowerShell lifecycle automation (`start.ps1`, `stop.ps1`, `restart.ps1`, `status.ps1`) and Docker Compose stack (`mysql`, `migrate`, `api`, `worker`, `frontend` Nginx reverse proxy) bound exclusively to `127.0.0.1`.

#### Documentation & Portfolio Release Suite (Phase 20)
- Authored [README.md](README.md), [CHANGELOG.md](CHANGELOG.md), [docs/API.md](docs/API.md), [docs/BENCHMARKS.md](docs/BENCHMARKS.md), [docs/DEMO.md](docs/DEMO.md), [docs/PORTFOLIO.md](docs/PORTFOLIO.md), [docs/SECURITY.md](docs/SECURITY.md).
- Created 7 Mermaid architecture diagrams in `docs/architecture/` and 11 sanitized desktop/mobile screenshots in `docs/screenshots/`.

### Security & Hardening (Phase 18)
- Resolved authentication, RBAC ownership isolation, SSRF validation on custom AI endpoints, PII masking (`id_number`, `account_number`, `routing_number`), prompt-injection sanitization, formula-injection neutralization in tabular exports, and error-message redaction across `DEF-18-01` through `DEF-18-18`.

### Known Limitations & Open Defects
- **`DEF-EXT-INV-ADDRESS` (Open)**: Deterministic party-block extraction in `backend/app/processors/extraction/invoice_extractor.py` (`_extract_party_block`) can capture trailing header text such as `customer_address = "Currency: USD"` on `invoice_01_standard.pdf` (preserved open across Pre-Phase 20 / Phase 20).
- **Benchmark Provenance**: Evaluation metrics reported in [docs/BENCHMARKS.md](docs/BENCHMARKS.md) are measured on internal synthetic dev (`50` docs + `14` edge cases) and frozen held-out (`24` docs + `6` edge cases) datasets.

### Third-Party License & Distribution Notes
- **Repository Root License**: Project code is licensed under [GNU AGPL version 3 only](LICENSE) (`AGPL-3.0-only`). Third-party components retain their respective licenses.
- **Copyleft Notice (`PyMuPDF`)**: `pymupdf==1.25.1` is licensed under **GNU AGPL-3.0**, requiring source disclosure for networked/hosted distribution unless replaced or commercially licensed from Artifex.
- **Permissive & Font Licenses**: System OCR (`Tesseract 5.5.3`) is `Apache-2.0`; direct frontend runtime dependencies (`react`, `react-dom`, `react-router-dom`, `axios`, `clsx`, `tailwind-merge`, `lucide-react`) are `MIT` or `ISC`; remaining backend Python packages are `MIT`, `BSD`, `Apache-2.0`, `Unlicense`, or `Dual License`; bundled fonts (`Fira Sans`, `Fira Code`) are licensed under **SIL OFL-1.1** (`frontend/src/assets/fonts/LICENSES.txt`).
