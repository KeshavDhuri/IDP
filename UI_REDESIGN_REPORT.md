# Pre-Phase 20 UI Redesign & Closure Audit Report (UI.1 – UI.6)

**Project:** Intelligent Document Processing (IDP) Platform  
**Visual Direction:** Concept 4 — *Modern Archival Workspace* (`light`-first default with explicit `dark` theme toggle and persistence)  
**Product Branding:** `IDP System`  
**Status:** Accepted for Final Commit & Pre-Phase 20 Sign-Off (Stopped before original Phase 20; Zero backend domain/security modifications)

---

## 1. Implementation Summary

All six Pre-Phase 20 redesign stages (**UI.1–UI.6**) and the post-UI.6 **Closure & Pre-Commit Audits** were completed without modifying backend logic, extraction engines, API contracts, schemas, confidence thresholds, or security/PII protections:

- **UI.1 — Design Foundation:** Defined semantic CSS custom properties (`--bg-canvas`, `--bg-panel`, `--bg-subtle`, `--border-edge`, `--text-ink`, `--text-ink-secondary`, `--text-ink-muted`, `--accent`, status tokens, and dark-mode counterparts) in [index.css](frontend/src/index.css) and mapped Tailwind tokens in [tailwind.config.js](frontend/tailwind.config.js). Bundled local SIL-OFL `Fira Sans` and `Fira Code` WOFF2 fonts under `frontend/src/assets/fonts/` with complete `OFL-1.1` license notices ([LICENSES.txt](frontend/src/assets/fonts/LICENSES.txt)), offline system serif/sans/mono fallbacks, and zero runtime CDN requests.
- **UI.2 — Shared UI Primitives:** Migrated shared primitives (`Button`, `Card`, `Badge`, `Input`, `Modal`, `Tabs`, `Skeleton`, `ActionMenu`) plus native motion primitives (`Stepper`, `FadeContent`, `CountUp`, `AnimatedList`) respecting `prefers-reduced-motion`. React Bits was excluded with zero added npm dependencies.
- **UI.3 — Application Shell & Login:** Replaced the legacy sidebar with Concept 4's compact horizontal navigation bar ([Topbar.jsx](frontend/src/components/layout/Topbar.jsx) + responsive mobile drawer [Sidebar.jsx](frontend/src/components/layout/Sidebar.jsx)). Redesigned [LoginPage.jsx](frontend/src/pages/LoginPage.jsx) with the asymmetric charcoal/ivory split, `IDP System` branding, and accurate `Authenticated Session` copy.
- **UI.4 — Dashboard, Documents & Upload:** Replaced standalone metric cards with the joined Concept 4 KPI ledger (`MetricCard`), added mobile 2x2 compaction, added chart Y-axis ticks/guides and `sr-only` data tables in [AnalyticsCharts.jsx](frontend/src/components/analytics/AnalyticsCharts.jsx), implemented `<md` mobile archival document cards alongside `>=md` tables ([DocumentRow.jsx](frontend/src/components/documents/DocumentRow.jsx), [DocumentTable.jsx](frontend/src/components/documents/DocumentTable.jsx)), and updated [UploadPage.jsx](frontend/src/pages/UploadPage.jsx) and [UploadDropzone.jsx](frontend/src/components/documents/UploadDropzone.jsx).
- **UI.5 — Document Review Workspace:** Converted [DocumentDetailsPage.jsx](frontend/src/pages/DocumentDetailsPage.jsx) into a persistent desktop split-pane workspace (`lg+`) with independent pane scrolling, native pipeline `Stepper` (`derivePipelineStages`), consolidated header actions, flattened hairline field ledgers (`h1 -> h2`), mobile `<md` `Open PDF` / `Download` fallback bar ([DocumentPreview.jsx](frontend/src/components/documents/DocumentPreview.jsx)), `#view=FitH&toolbar=0&navpanes=0` iframe framing, and full-width mobile structured tables (`line_items`) below action icons ([ExtractionField.jsx](frontend/src/components/extraction/ExtractionField.jsx)).
- **UI.6 & Closure Audit Fixes:** Migrated [ProcessingPage.jsx](frontend/src/pages/ProcessingPage.jsx), [AnalyticsPage.jsx](frontend/src/pages/AnalyticsPage.jsx), [SettingsPage.jsx](frontend/src/pages/SettingsPage.jsx), [ExportDialog.jsx](frontend/src/components/exports/ExportDialog.jsx), and [ToastContext.jsx](frontend/src/context/ToastContext.jsx); activated `'light'` default in [ThemeContext.jsx](frontend/src/context/ThemeContext.jsx) and [index.html](frontend/index.html); replaced misleading `Encrypted Session` copy with `Authenticated Session` in [LoginPage.jsx](frontend/src/pages/LoginPage.jsx); fixed confirmed keyboard focus-trap defects in [Modal.jsx](frontend/src/components/ui/Modal.jsx) and [Sidebar.jsx](frontend/src/components/layout/Sidebar.jsx); and documented `DEF-EXT-INV-ADDRESS` in [defect_register.md](evaluation/results/defect_register.md).

---

## 2. Changed Files

`git diff --stat backend/` confirmed **0 modified files** in `backend/`, and `frontend/package.json`, `docker-compose.yml`, `frontend/Dockerfile`, and `frontend/nginx.conf` were untouched (0 added npm packages).

- **Configuration & Documentation:**
  - `.gitignore` *(added `.agent/` and `.impeccable/`)*
  - `DESIGN.md`, `PRODUCT.md`, `UI_REDESIGN_PLAN.md`, `UI_REDESIGN_REPORT.md`
  - `evaluation/results/defect_register.md` *(added Section 4 for `DEF-EXT-INV-ADDRESS`)*
- **Frontend Core, Config & Assets:**
  - `frontend/index.html`, `frontend/tailwind.config.js`, `frontend/src/index.css`, `frontend/src/App.jsx`
  - `frontend/src/assets/fonts/*` (10 local `Fira Sans` & `Fira Code` WOFF2 font files + full `SIL OFL-1.1` `LICENSES.txt`)
  - `frontend/src/context/ThemeContext.jsx` *(new)*, `frontend/src/context/ToastContext.jsx`
  - `frontend/src/components/auth/ProtectedRoute.jsx`
- **UI Primitives & Layout:**
  - `frontend/src/components/ui/Badge.jsx`, `Button.jsx`, `Card.jsx`, `Input.jsx`, `Modal.jsx`, `Skeleton.jsx`, `Tabs.jsx`
  - `frontend/src/components/ui/ActionMenu.jsx`, `AnimatedList.jsx`, `CountUp.jsx`, `FadeContent.jsx`, `Stepper.jsx` *(new)*
  - `frontend/src/components/layout/AppShell.jsx`, `Sidebar.jsx`, `Topbar.jsx`
- **Feature Components:**
  - `frontend/src/components/analytics/AnalyticsCharts.jsx`
  - `frontend/src/components/classification/ClassificationPanel.jsx`
  - `frontend/src/components/dashboard/MetricCard.jsx`, `ProcessingActivity.jsx`, `RecentDocuments.jsx`
  - `frontend/src/components/documents/DocumentPreview.jsx`, `DocumentRow.jsx`, `DocumentTable.jsx`, `UploadDropzone.jsx`
  - `frontend/src/components/exports/ExportDialog.jsx`
  - `frontend/src/components/extraction/ConfidenceIndicator.jsx`, `ExtractionField.jsx`, `ExtractionPanel.jsx`
  - `frontend/src/components/processing/ProcessingPipeline.jsx`, `RawTextViewer.jsx`
  - `frontend/src/components/workflows/WorkflowBadge.jsx`, `WorkflowPanel.jsx`
- **Pages:**
  - `frontend/src/pages/LoginPage.jsx`, `DashboardPage.jsx`, `DocumentsPage.jsx`, `UploadPage.jsx`, `DocumentDetailsPage.jsx`, `ProcessingPage.jsx`, `AnalyticsPage.jsx`, `SettingsPage.jsx`

---

## 3. Test Counts, Build & Final Docker Smoke Results

| Check | Outcome | Timing Relative to Final Code Edit | Observed Result |
|---|---|---|---|
| **Frontend Error Utility Unit Tests** (`node --test tests/errorMessage.test.mjs`) | **PASS** | After final code edits (`Modal.jsx`, `Sidebar.jsx`, `LoginPage.jsx`) | `7/7 passed` across `2 suites` (`0` failed, `0` skipped, `82.43ms`) |
| **Frontend Production Build** (`npm run build` / `vite build`) | **PASS** | After final code edits | `✓ built in 3.70s`, `1697` modules transformed, emitted `dist/index.html`, CSS/JS bundles, and all `10` `.woff2` local font assets |
| **Static Impeccable Source Scan** (`impeccable detect --json frontend/src`) | **PASS** | After final code edits | `[]` (`0` findings, exit code `0`) |
| **Backend Unit & API Suite** (`.\.venv\Scripts\python.exe -m pytest -q`) | **PASS** | UI.6 run (`backend/` untouched since — 0 backend files modified) | `274 passed, 7 warnings in 69.84s` (`0` failed, `0` skipped; requires unsandboxed MySQL `127.0.0.1:3306` access) |
| **Final Docker Rebuild & Live Smoke** (`.\start.ps1 -Mode docker -AI -Build -NoBrowser`, `.\stop.ps1 -Mode docker`) | **PASS** | After ALL final frontend edits (`Modal.jsx` + `Sidebar.jsx` included) | Rebuilt all 4 images (`project-frontend` emitted all `10` `.woff2` fonts); `mysql`, `api`, `worker`, `frontend` reached `healthy`; `/health` reported `database_connected: true`, `ocr_available: true`, `ai_enabled: true`; `Fira Sans:400/500/600/700` & `Fira Code:400 600` loaded (`failedAssets: []`, `externalReqs: []`); `320x568` zero overflow (`314 <= 314`) + `Open PDF` (`blob:`, `_blank`) + `Download` (`%PDF-`); `12/12` Tab focus trap verified on `320px` drawer & `1440px` modal + `Escape` focus return; cross-user isolation (`404`) + unauthenticated `/settings` redirect (`/login`); deleted smoke doc (`HTTP 200`), removed empty synthetic test accounts (`deleted_empty_users= 2`), preserved existing Phase 19 account (`3` docs), and stopped cleanly preserving volumes |
| **Legacy Tailwind Class Audit** (`Select-String`) | **PASS** | UI.6 post-polish | Only 2 solid button `text-white` classes in `Button.jsx` and 4 CSS custom properties in `index.css` |

---

## 4. MAT / DEF Regression Matrix (Full Coverage)

All **MAT-01–MAT-30**, **DEF-18-17**, and **DEF-18-18** entries match [manual_acceptance_checklist.md](evaluation/results/manual_acceptance_checklist.md) and [defect_register.md](evaluation/results/defect_register.md):

| ID | Area / Check | Final Status | Observed Browser & API Evidence |
|---|---|---|---|
| **MAT-01** | Fresh User Registration | **PASS** | Registered isolated synthetic accounts (`POST /api/v1/auth/register` HTTP `201`), landed on `/dashboard` cleanly |
| **MAT-02** | Wrong Password & Error Clarity | **PASS** | Wrong password displayed actionable `Invalid email or password` alert; remained on `/login` |
| **MAT-03** | Session Reload & Route Guard | **PASS** | `F5` reload kept `/dashboard`; after Sign Out, `/documents` and `/settings` redirected cleanly to `/login` |
| **MAT-04** | Empty & Populated Dashboard Metrics | **PASS** | Verified empty workspace on new registration and populated seeded workspace (`21` docs, `96%`, `9` review, `20` classified) |
| **MAT-05** | Valid Native PDF Upload | **PASS** | `invoice_01_standard.pdf` uploaded and queued cleanly (`HTTP 201`) |
| **MAT-06** | 6-Category Batch Upload | **PASS** | Uploaded `resume_01_single_col.pdf`, `receipt_01_retail.pdf`, `bank_01_checking.pdf`, `legal_01_mutual_nda.pdf`, `academic_01_btech_transcript.pdf`, `unknown_01_release_notes.pdf`; all `6/6` persisted (`docsListed: 6`) and reached `completed` |
| **MAT-07** | Unsupported File Extension Rejected | **PASS** | `.exe` upload rejected with `"Invalid format. Only PDF, PNG, and JPEG documents are supported."` |
| **MAT-08** | Spoofed Magic-Bytes File Rejected | **PASS** | Spoofed PDF header returned HTTP `400` and `"File content does not match the expected format for 'application/pdf'. File signature mismatch."` |
| **MAT-09** | Corrupted / Encrypted / >100p PDF | **PASS** | `edge_01_empty_0byte.pdf` rejected HTTP `400` (`"Uploaded file is empty (0 bytes)."`), while `edge_02_corrupted.pdf`, `edge_03_encrypted.pdf`, and `edge_06_excess_pages_110.pdf` each transitioned gracefully to `failed`; worker & `/health` remained `healthy` |
| **MAT-10** | Async Job Submission & Polling | **PASS** | Uploaded documents automatically queued and polled to terminal `completed` / `failed` state |
| **MAT-11** | Live Tesseract OCR (PNG / Scanned) | **PASS** | `academic_02_percentage_cert.png` processed live via Tesseract OCR + extraction (`7 Fields`); seeded scanned PDF (`pymupdf+tesseract`) verified |
| **MAT-12** | Preview Canvas, Raw Text & Pipeline | **PASS** | Verified `#view=FitH` PDF blob stream preview, mobile `Open PDF` / `Download` fallback, `Raw OCR Text`, and `Pipeline & Specs` tabs |
| **MAT-13** | Scalar Fields, Confidence & Line Items | **PASS** | Invoice review (`13 Fields`) rendered scalars, confidence indicators, and full-width `line_items` table (`327px` width at `390px` mobile) |
| **MAT-14** | Sensitive Identifier Masking | **PASS** | Verified masked values (`**********0001`, `is_sensitive: true` + `Sensitive` UI indicator on identity specimen; `********3456`, `is_sensitive: true` on bank statement) |
| **MAT-15** | Prompt & Formula Injection Safety | **PASS** | On `edge_08_prompt_injection.pdf` (`pwnedInVendor: false`) and `edge_09_formula_injection.pdf` (`formulaUiLiteral: true`, `xssTriggered: false`) + CSV formula prefixing (`formulaInjectionEscaped: true`) |
| **MAT-16** | Field Edit, Validation & Approval | **PASS** | Entered `"not-a-number"` into `total_amount` -> rendered validation error `"Amount must be a valid non-negative number."`; approved flagged field; saved `"715.00"` showing `Human Edited` |
| **MAT-17** | Classification & Manual Override | **PASS** | Overrode category via `Human Oversight:` combobox + `Override & Verify` to `Legal Document`; persisted with `Verified` indicator across page reload |
| **MAT-18** | Workflow Queue & Audit History | **PASS** | Triggered `Approve Workflow`; `Approved` badge and `Workflow Audit History` persisted cleanly across page reload |
| **MAT-19** | Reprocess Preserves Human Edits | **PASS** | Edited `total_amount` to `"715.50"`, executed `Run Unified Job` to completion; verified `total_amount` retained `"715.50"` (`is_edited: true`) |
| **MAT-20** | Search, Snippets, Filters & Pagination | **PASS** | Live search rendered `<mark>` snippet highlights (`3` matches), category/archive filters, sorting & pagination |
| **MAT-21** | Rename, Archive, Archived View & Restore | **PASS** | Verified live Archive -> `Archived` view -> `Restore` -> `Active` view AND inline `Rename` persisting across reload |
| **MAT-22** | Bulk Actions & Delete Confirmation Guard | **PASS** | Bulk-selected `2` rows -> Delete modal opened & safely cancelled; confirmed permanent deletion cleanly removed synthetic test documents |
| **MAT-23** | CSV / JSON / XLSX Downloads & Safety | **PASS** | Live downloads verified: formula-escaped CSV, sanitized JSON (`16` docs, `hasRawTextLeak: false`), and multi-sheet `.xlsx` workbook (`16` sheets inspected via `openpyxl`) |
| **MAT-24** | Excel `>32,767` Char Truncation Warning | **PASS** | Saved `33,600`-char string via UI edit -> exported XLSX (`HTTP 200`, `x-export-warning-count: 21`) -> inspected `Export Metadata` worksheet confirming `warning_21`: `"Excel cell limit (32,767 characters) truncated 2 field value(s); export as JSON or CSV for full lossless text."` |
| **MAT-25** | Analytics Presets & CSV/PDF Reports | **PASS** | Date presets updated views cleanly; exported `22`-line CSV report and `%PDF-` binary PDF report |
| **MAT-26** | Responsive Viewports (`390`/`320`) & Hygiene | **PASS** | Zero horizontal overflow at `1440`, `1024`, `768`, `390`, `320px` in Light & Dark across all routes; zero unexpected runtime errors |
| **MAT-27** | Rule-Based Extraction Mode | **PASS** | Processed `invoice_01_standard.pdf` under `Rule-Based` (`INV-2026-1001`) cleanly |
| **MAT-28** | Live AI Mode (`Ollama qwen2.5:3b`) | **PASS** | Processed `academic_02_percentage_cert.png` under `AI` (`7 Fields`) with Ollama active |
| **MAT-29** | Default Hybrid Selective Invocation | **PASS** | Processed `invoice_01_standard.pdf` under `Hybrid`, completed `invoice` |
| **MAT-30** | Ollama Unavailable Graceful Fallback | **PASS** | Launched native stack with unreachable local AI endpoint (`11499/v1`); submitted `Hybrid` jobs on `invoice_01_standard.pdf` and `unknown_01_release_notes.pdf`; job finished **`succeeded`** (`100%`, `completed`), workspace rendered cleanly without UI crash |
| **DEF-18-17** | Structured JSON Error Unwrapping | **PASS** | `7/7` unit tests (`extractApiErrorMessage` / `extractApiErrorMessageAsync`) + live login/upload API error alerts |
| **DEF-18-18** | Horizontal Tabs Overflow & Review Grid `min-w-0` | **PASS** | Verified [Tabs.jsx](frontend/src/components/ui/Tabs.jsx) (`overflow-x-auto`, `role="tablist"`, `role="tab"`, `aria-selected`) & [DocumentDetailsPage.jsx](frontend/src/pages/DocumentDetailsPage.jsx) (`min-w-0`) across `320`, `390`, `768`, `1024`, `1440px` (`0` overflow) |

### Workspace, Accessibility & Security Controls Verified
- **Independent Review Pane Scrolling (`1440x680`):** In `Pipeline & Specs` view, left scroll container (`scrollHeight=825 > clientHeight=432`) and right pane (`scrollHeight=2522 > clientHeight=480`) scrolled independently (`window.scrollY` untouched; on `Document Canvas` PDF, native `<iframe src="blob:...">` scrolls internally).
- **Mobile PDF Fallback (`390x844` & `320x568`):** `Open PDF` verified with `blob:` URL + `target="_blank"`, and `Download` button downloaded valid `invoice_01_standard.pdf` (`%PDF-`).
- **Focus Traps, Escape & Focus Return:** Confirmed and fixed Tab leakage in [Modal.jsx](frontend/src/components/ui/Modal.jsx) and [Sidebar.jsx](frontend/src/components/layout/Sidebar.jsx); verified in both Native and rebuilt Docker builds (`12/12`–`15/15` Tab key presses trapped inside `[role="dialog"]`, `Escape` dismissed both, and focus returned to triggering controls).
- **Role / Ownership & Auth Restrictions:** Cross-user API document access returned `404` and blocked `/documents/:id` UI; unauthenticated `/settings` and `/documents` redirected to `/login`.

---

## 5. Impeccable Findings (Light & Dark Live CDP + Static Source)

- **Static Source Scan (`frontend/src`):** `[]` (`0` findings).
- **Authenticated Live CDP Scan — Light Theme (`1440x900`, 7 routes):** `0` errors, `0` `skipped-heading` (`h1 -> h2` strict), `0` overflow, `0` decorative AI-slop warnings. Expected `cream-palette` (`#FBF9F5` light ground), minor `11px` badge `tiny-text` (`/dashboard` `1`, `/documents` `3`, `/processing` `4`, review `3`), `straggler` advisories (`/upload` `2`), `1` `line-length` (`~110` chars classification reasoning), and `3` table/list `nested-cards` DOM heuristics (`/analytics` `2`, review `1`).
- **Authenticated Live CDP Scan — Dark Theme (`1440x900`, `/login` + 7 authenticated routes):** `/login` (`0` findings), `/settings` (`0` findings), `/upload` (`2` `straggler` advisories), `/dashboard` (`1` `tiny-text`), `/documents` (`3` `tiny-text`), `/processing` (`4` `tiny-text`), `/analytics` (`2` `nested-cards`), review (`3` `tiny-text`, `1` `line-length`, `1` `nested-cards`). `0` contrast, overflow, or skipped-heading warnings.

---

## 6. Visual Evidence and Screenshot Paths

All baseline (`redesign_baseline_*.png`) and final Concept 4 captures are stored locally in `.playwright-mcp/screenshots/` (git-ignored):

- `ui6_login_light_1440.png`
- `ui6_dashboard_light_1440.png`, `ui6_dashboard_dark_1440.png`, `ui6_dashboard_mobile_390.png`, `ui6_dashboard_mobile_320.png`
- `ui6_documents_light_1440.png`, `ui6_documents_dark_1440.png`, `ui6_documents_mobile_320.png`
- `ui6_upload_light_1440.png`, `ui6_upload_dark_1440.png`
- `ui6_processing_light_1440.png`, `ui6_processing_dark_1440.png`
- `ui6_analytics_light_1440.png`, `ui6_analytics_dark_1440.png`, `ui6_analytics_mobile_390.png`
- `ui6_settings_light_1440.png`, `ui6_settings_dark_1440.png`, `closure_docker_review.png`
- `ui6_review_light_1440.png`, `ui6_review_dark_1440.png`, `ui6_review_mobile_320.png`, `ui6_review_mobile_390_fields.png`

---

## 7. Backlog Resolution Status

| Category | Backlog Item | Status | How Resolved / Verified |
|---|---|---|---|
| **Dashboard** | Mobile 2x2 KPI ledger | **Resolved** | `grid-cols-2 lg:grid-cols-4` (`min-w-0`); `kpi2x2: true` with zero overflow at `390px` & `320px` |
| **Dashboard / Analytics** | Sparse chart readability & accessible summaries | **Resolved** | Y-axis ticks, dashed gridlines, sparse bar sizing, CSS custom property chart palette, wrapped `sr-only` `<table>` summaries |
| **Documents** | Mobile cards exposing metadata & actions without overflow | **Resolved** | Added `<article>` mobile ledger (`md:hidden`) in `DocumentRow.jsx` / `DocumentTable.jsx` while preserving desktop table (`hidden md:block`) and dark contrast |
| **Document Review** | Blank PDF preview at 320px + fallback | **Resolved** | `#view=FitH&toolbar=0&navpanes=0`, header `Open` / `Download`, plus `<md` `Open PDF` / `Download` fallback bar tested live at `390x844` & `320x568` |
| **Document Review** | Full-width structured table (`line_items`) on mobile | **Resolved** | Full-width stacked structured rows below action buttons (`327px` table width at `390px`) |
| **Document Review** | Card nesting, consolidated actions, independent scroll, honest `Stepper` | **Resolved** | Hairline ledgers (`border-y`/`divide-y`), header `Export` consolidation, independent left/right scroll verified, `derivePipelineStages` active review states |
| **Accessibility & Auth Copy** | Misleading `Encrypted Session` copy + Modal/Drawer focus traps | **Resolved** | Replaced with `Authenticated Session` (`LoginPage.jsx`); fixed Tab focus traps in `Modal.jsx` and `Sidebar.jsx` |

---

## 8. Confirmed Pre-Existing Defects (Out of Scope / Open)

- **`DEF-EXT-INV-ADDRESS` (`customer_address = "Currency: USD"` on `invoice_01_standard.pdf`):**  
  - Recorded as an open defect in [defect_register.md](evaluation/results/defect_register.md) (Section 4). Root cause confirmed in [invoice_extractor.py](backend/app/processors/extraction/invoice_extractor.py) (`_extract_party_block`); left unmodified per UI redesign scope.

---

## 9. Unresolved Issues & Acceptance Status

- **Intentional Impeccable Advisories Retained:** `cream-palette` (`#FBF9F5` light canvas), `11px` compact badge `tiny-text`, `/upload` `straggler` notices, and 3 data-table/list `nested-cards` heuristics remain by design for archival density.
- **Database & Runtime Cleanup Verified:** Both Native and Docker stacks were cleanly stopped (`.\status.ps1` inactive). All temporary local MySQL and Docker synthetic smoke/closure records were removed (`deleted_empty_users= 2` in Docker volume, preserving existing Phase 19 synthetic account & `3` documents).
- **Acceptance Status:** **ACCEPTED FOR FINAL COMMIT & PRE-PHASE 20 SIGN-OFF** — All MAT-01–MAT-30, DEF-18-17/18, rebuilt Docker smoke verification, focus-trap/keyboard accessibility, Light/Dark responsive checks (`1440`–`320px`), documentation/license hygiene, and build/test gates passed with zero backend mutations.
