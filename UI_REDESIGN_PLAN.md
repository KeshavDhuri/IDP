# UI Redesign Implementation Plan (`UI_REDESIGN_PLAN.md`)

**Target Scope:** Pre-Phase 20 audit & planning (`frontend/` only; zero backend, API, database, or deployment changes).  
**Design Authority:** [DESIGN.md](DESIGN.md) (Concept 4 — Modern Archival Workspace) & [PRODUCT.md](PRODUCT.md).
**Dependencies Policy:** Zero new npm dependencies required; build cleanly on existing React 18, Tailwind CSS 3.4, `lucide-react`, `clsx`, and `tailwind-merge`. Fonts (`Fira Sans`, `Fira Code`) are self-hosted locally in `frontend/src/assets/fonts/` with system fallbacks (`Georgia` serif for major headings) and zero runtime CDN requests. Lightweight transition/progress primitives (`Stepper`, `FadeContent`, `CountUp`, `AnimatedList`) are implemented natively as zero-dependency, `prefers-reduced-motion`-safe local components.

---

## 1. Baseline Audit Summary & Evidence

### 1.1 Automated & Live Audit Findings
- **Impeccable Source Scan (`impeccable detect frontend/src`):**
  - `[overused-font]` in `frontend/src/index.css:10` (`'Inter'`).
- **Impeccable Live URL Scan (`impeccable detect http://127.0.0.1:5173`):**
  - `[icon-tile-stack]`: `48x48px` rounded-square icon container above `<h1>` on `/login`.
  - `[nested-cards]`: Card-inside-card nesting on `/login` (and visually confirmed across `/dashboard`, `/documents/:id`, `/analytics`).
  - `[low-contrast]` (advisory): Input placeholders `#64748b` on `#0a0f1a` measured `4.0:1` (< `4.5:1` WCAG AA minimum).
- **Playwright DOM & Visual Inspection Findings (16 baseline screenshots across 8 routes at `1440x900` & `390x844`):**
  - **A11y / Semantics:** `unnamedButtons: 3` on `/documents` (missing `aria-label` on icon-only controls including sidebar close, mobile menu, detail back button, modal close); missing `autocomplete` attributes on `/login` (`verbose` browser warning); `153` leaf text elements `< 11px` (`text-[10px]`).
  - **Table & Layout Bugs:** On `/dashboard` (`1440x900`), `RecentDocuments` clips the `Inspect` button on the right edge (`Inspe` cut off) and `Academic Certificate` badge overlaps `41.2 KB` in the `Size` column.
  - **Information Density & Redundancy:** Duplicate page titles (`Topbar` `<h1>` + page `<h2>`); 3 redundant engine status badges on `/dashboard`; 8-button header wrap on `/documents/:id`; 4 stacked pill badges per row in `DocumentTable`; `Document Canvas` hidden behind a tab separate from `Structured Fields & Review` on `/documents/:id`.

### 1.2 Baseline Screenshots (Synthetic Test Account)
Stored in `.playwright-mcp/screenshots/` (gitignored):
- `redesign_baseline_login_desktop.png` / `redesign_baseline_login_mobile.png`
- `redesign_baseline_dashboard_desktop.png` / `redesign_baseline_dashboard_mobile.png`
- `redesign_baseline_documents_desktop.png` / `redesign_baseline_documents_mobile.png`
- `redesign_baseline_doc_detail_desktop.png` / `redesign_baseline_doc_detail_mobile.png`
- `redesign_baseline_upload_desktop.png` / `redesign_baseline_upload_mobile.png`
- `redesign_baseline_processing_desktop.png` / `redesign_baseline_processing_mobile.png`
- `redesign_baseline_analytics_desktop.png` / `redesign_baseline_analytics_mobile.png`
- `redesign_baseline_settings_desktop.png` / `redesign_baseline_settings_mobile.png`

---

## 2. Proposed Implementation Order (Phased Rollout)

Execute in 6 sequential stages (`UI.1`–`UI.6`, distinct from original Phase 20) so every build remains runnable, testable, and reversible:

1. **Stage UI.1 — Foundation Tokens, Typography & Theme Mode (`index.html`, `tailwind.config.js`, `index.css`, `ThemeContext`)**
2. **Stage UI.2 — Core UI Primitives (`components/ui/*`)**
3. **Stage UI.3 — Application Shell & Authentication (`AppShell`, `Sidebar`, `Topbar`, `LoginPage`)**
4. **Stage UI.4 — Primary Workspaces (`DashboardPage`, `DocumentsPage` + `DocumentTable` / `DocumentRow`, `UploadPage`)**
5. **Stage UI.5 — Split-Pane Review Workspace (`DocumentDetailsPage`, `DocumentPreview`, `ExtractionPanel`, `ClassificationPanel`, `WorkflowPanel`, `ProcessingPipeline`, `RawTextViewer`)**
6. **Stage UI.6 — Operations, Analytics & Settings (`ProcessingPage`, `AnalyticsPage`, `AnalyticsCharts`, `SettingsPage`, `ExportDialog`) + Light-Default Switch & Full Verification**

---

## 3. Page-by-Page Implementation Plan

### Stage UI.1 — Tokens, Typography & Theme Infrastructure
- **Files:** `frontend/index.html`, `frontend/tailwind.config.js`, `frontend/src/index.css`, `frontend/src/context/ThemeContext.jsx` (new, lightweight local-storage light/dark toggle), `frontend/src/App.jsx` (mount `ThemeProvider`), `frontend/src/assets/fonts/` (locally hosted SIL-OFL `Fira Sans` & `Fira Code` WOFF2 files).
- **Changes:**
  - Remove Google Fonts CDN `<link>` requests from `index.html`; self-host `Fira Sans` and `Fira Code` locally with clean system fallbacks (`'Fira Sans', 'Segoe UI', system-ui, sans-serif` and `'Fira Code', ui-monospace, monospace`).
  - Define semantic CSS custom properties (`--bg-canvas`, `--bg-surface`, `--text-primary`, `--text-muted`, `--border-strong`, `--accent-primary`, status tokens) supporting both Light and Dark modes with WCAG AA contrast (`>= 4.5:1` text/placeholder, `>= 3:1` control borders/indicators).
  - Preserve `'dark'` as the default initial theme during `UI.1`–`UI.5` incremental migration so existing surfaces remain intact; activate `'light'` as default only in `UI.6` after all surfaces are migrated and verified.
  - Add inline pre-paint theme initialization script in `index.html` to prevent initial theme flashing.
- **Regression Risks:** Hardcoded `text-white`, `bg-surface-950`, `border-slate-800` classes across pages will remain styled accurately while default is `'dark'` during `UI.1`–`UI.5`, then transition cleanly as semantic token classes are adopted across `UI.2`–`UI.6`.
- **Acceptance Criteria:** Zero `[overused-font]` or `[low-contrast]` findings in Impeccable detector; zero runtime external font requests; `npm test` and `npm run build` succeed; persistent Light/Dark theme state survives reload without flash.

### Stage UI.2 — Shared UI Primitives (`frontend/src/components/ui/*`)
- **Files:** `Button.jsx`, `Card.jsx`, `Badge.jsx`, `Input.jsx`, `Modal.jsx`, `Tabs.jsx`, `Skeleton.jsx`, plus new zero-dependency `DropdownMenu.jsx` (or `ActionMenu.jsx` using `position: fixed`/portal escape & `Escape`/arrow-key support).
- **Changes:**
  - Standardize `rounded-md` (controls) and `rounded-lg` (surfaces); remove glow shadows.
  - Raise minimum text size in `Badge` and `Tabs` from `10px` to `11px`–`12px`.
  - Add accessible `aria-label="Close dialog"`, `role="dialog"`, `aria-modal="true"`, and `aria-labelledby` to `Modal.jsx`.
  - Add `focus-visible:ring-2` consistent focus rings across `Button`, `Input`, and `Tabs`.
  - Keep `Tabs.jsx` `w-full max-w-full overflow-x-auto` (`DEF-18-18` regression protection).
- **Regression Risks:** Changing `Button` or `Tabs` text/roles could affect Playwright selectors (`role="tab"`, button labels). Preserve exact `role="tab"` and visible button text labels.
- **Acceptance Criteria:** All primitives support Light & Dark tokens, WCAG AA contrast, and `44px` touch target compliance on mobile breakpoints.

### Stage UI.3 — Horizontal Application Shell & Asymmetric Auth (`AppShell`, `Topbar`, `MobileDrawer`, `LoginPage`)
- **Files:** `AppShell.jsx`, `Topbar.jsx` (replacing desktop `Sidebar.jsx` with horizontal topbar + mobile slide-over drawer), `LoginPage.jsx`.
- **Changes:**
  - **LoginPage:** Asymmetric split layout (charcoal left archival capability panel + prominent warm-ivory/white right auth card with clear brand mark, `Sign In` / `Create Account` tabs, `autoComplete` attributes, `Fill Dev Placeholder` DEV helper, and `extractApiErrorMessage` error alerts).
  - **Horizontal Topbar (`h-14`):** Dynamic routes (`Dashboard`, `Documents`, `Upload`, `Processing & Queue`, `Analytics`, `Settings`), theme toggle (`Light` / `Dark`), `Engine Ready` status, `Upload`, `Sign Out`. Fix mobile (`<sm`) overlap by condensing topbar to `Menu` + `IDP` + `Upload`, placing `Engine Ready` and `Sign Out` access cleanly at the top of the mobile slide-over drawer.
- **Regression Risks:** `MAT-01`, `MAT-02`, `MAT-03` rely on `Sign In`, `Create Account`, `Email Address`, `Password`, `Full Name`, and `Logout` / `Sign Out` controls. Keep exact accessible names/labels.
- **Acceptance Criteria:** Zero `[icon-tile-stack]`, `[nested-cards]`, `[low-contrast]`, or `unnamedButtons` on `/login` and app shell; zero mobile topbar overlap at `320px`/`390px`; `MAT-01`–`MAT-03` pass.

### Stage UI.4 — Dashboard, Document Repository & Upload
- **Files:** `DashboardPage.jsx`, `MetricCard.jsx`, `RecentDocuments.jsx`, `ProcessingActivity.jsx`, `DocumentsPage.jsx`, `DocumentTable.jsx`, `DocumentRow.jsx`, `UploadPage.jsx`, `UploadDropzone.jsx`.
- **Changes:**
  - **DashboardPage:** Editorial serif `<h1>` + integrated 4-cell joined KPI ledger (`CountUp` reduced-motion safe) + restored **Recent Processing Trends** & **Review Queue Workload** (`AnimatedList`) + full-width compact `RecentDocuments` table separating confidence % from workflow approval status. Move `Pipeline Capabilities` to `/settings` and remove embedded dashboard dropzone.
  - **DocumentsPage / Table / Row:** Dynamic search/filters toolbar (`Search` w/ unclipped placeholder, `Scope`, `Active/Archived/All`, `Filters`, `Export`, `Refresh`); compact single/two-line `DocumentRow` with primary `Review` button + portal `ActionMenu` for secondary actions; preserve `HighlightText` safe text-node rendering (`MAT-15`).
  - **UploadPage:** Remove duplicate header, streamline pipeline options bar above `UploadDropzone`, preserving extension validation and `extractApiErrorMessage` (`MAT-05`–`MAT-08`).
- **Regression Risks:** `MAT-04`–`MAT-09`, `MAT-20`–`MAT-24` interact with search, filters, pagination, bulk checkboxes, and row actions. Preserve clear labels and `errorMessage.js` handling.
- **Acceptance Criteria:** Zero clipped columns or overlapping badges on `/dashboard` and `/documents` at `320px`–`1440px`; distinct confidence % vs approval status; `MAT-04`–`MAT-09` and `MAT-20`–`MAT-24` pass.

### Stage UI.5 — Full-Height Split-Pane Document Review (`/documents/:id`)
- **Files:** `DocumentDetailsPage.jsx`, `DocumentPreview.jsx`, `ExtractionPanel.jsx`, `ExtractionField.jsx`, `ConfidenceIndicator.jsx`, `ClassificationPanel.jsx`, `WorkflowPanel.jsx`, `ProcessingPipeline.jsx`, `RawTextViewer.jsx`.
- **Changes:**
  - **Compact Detail Header:** Back link (`aria-label="Back to Document Repository"`), serif filename (`h1`), `#ID`, separate `Confidence` pill vs `Workflow` status pill, `Actions` overflow menu (`Run Unified Job`, `Re-classify`, `Re-extract`, `Export`, `Rename`, `Archive`, `Delete`, `Refresh`), and `Reject` / `Approve Workflow` buttons.
  - **Interactive 6-Stage `Stepper` Bar:** Expandable stage execution summary (`Validated`, `Text/OCR`, `Layout`, `Classified`, `Extracted`, `Review`).
  - **Full-Height Independent Split-Pane (`lg:grid-cols-12`, `lg:h-[calc(100vh-140px)]`):**
    - **Left Pane (`overflow-y-auto`):** Persistent `Document Canvas` (`DocumentPreview`) with top switcher (`Canvas` | `Raw OCR Text` | `Specs & Pipeline`).
    - **Right Pane (`overflow-y-auto`):** Compact `Classification & Routing` override + `Structured Fields & Verification` (`All`, `Review Needed`, `Edited`, `Approved`), inline edit/save/approve, masked PII (`**********0001`), inert rendering (`MAT-15`).
  - **Mobile/Tablet (`<lg`):** Scrollable `Tabs` (`Fields`, `Canvas`, `Raw Text`, `Classification & Workflow`, `Pipeline`) preserving `DEF-18-18` across `320px`/`375px`/`390px`/`768px`.
- **Regression Risks:** High interaction density (`MAT-10`–`MAT-19`, `MAT-26`, `MAT-28`–`MAT-30`). Must verify that moving `Preview` out of an exclusive desktop tab into a persistent left pane keeps `Raw Text`, `Pipeline`, `ClassificationPanel`, `WorkflowPanel`, `Edit`/`Approve` field controls, `Copy JSON`, and `Re-extract` reachable and keyboard-accessible on both desktop and mobile.
- **Acceptance Criteria:** Simultaneous side-by-side preview + extraction editing on `1440px` and `1024px`; zero horizontal tab overflow at `320px`/`375px`/`390px`/`768px`; `MAT-10`–`MAT-19` and `MAT-26` pass.

### Stage UI.6 — Processing Queue, Analytics, Settings & Final Verification
- **Files:** `ProcessingPage.jsx`, `AnalyticsPage.jsx`, `AnalyticsCharts.jsx`, `SettingsPage.jsx`, `ExportDialog.jsx`, `ToastContext.jsx`.
- **Changes:**
  - **ProcessingPage:** Remove duplicate header; flatten queue bucket filters (`All`, `Queued/Running`, `Awaiting Review`, `Failed`) and job history table with `tabular-nums` latency/attempt columns and single-line status pills.
  - **AnalyticsPage & AnalyticsCharts:** Remove duplicate header; consolidate top report bar (`Range` + `Report Type` + `Export CSV` / `Export PDF`); add accessible `aria-label` / data-table fallback summaries for SVG/bar charts; flatten nested breakdown boxes (`Workflow Queue Bottlenecks`, `Common Validation Failures`, `Export History`).
  - **SettingsPage:** Host the relocated `Pipeline Capabilities` status grid cleanly alongside `User Account`, `Database`, `Storage`, and `AI Provider` diagnostics using flattened key-value dividers.
  - **Visual-Review Backlog (Recorded after UI.4/UI.5):**
    - Mobile repository: expose essential document status and actions without mandatory horizontal scrolling.
    - Mobile KPI ledger: compact 2x2 layout where feasible.
    - Improve sparse-data chart presentation and axis labels.
    - Standardize branding and simplify technical UI copy.
    - Preserve corrected dark-mode filename/control contrast.
  - **Verification Gate:** Run `npm test` (`errorMessage.test.mjs`), `npm run build`, backend test suite check, `impeccable detect` (source + live URL), and full Playwright MCP regression pass across desktop (`1440x900`) and mobile (`320px`, `390x844`, `768px`).
- **Acceptance Criteria:**
  - Zero Impeccable errors (`0 anti-patterns`), zero console/page errors, zero horizontal overflow at `320px`+, all automated tests and affected Playwright acceptance scenarios pass.
  - **Anti-AI-Aesthetic Policy Gate (verified across all redesigned pages):**
    - Zero decorative gradients, glows, or glassmorphism (`bg-gradient-*`, glow shadows, decorative `backdrop-blur`).
    - Zero excessive pill badges (meaningful status indicators retained; no stacked pill soup).
    - Zero fake macOS/browser window chrome, decorative background grids, or dot patterns.
    - Zero decorative sparkle/rocket/lightning icons, `icon-tile-stack` containers, floating animations, or repetitive feature grids.
    - Zero redundant nested cards (`Card` inside `Card`).
    - Zero generic AI marketing copy, buzzwords, fabricated claims, or redundant descriptions; concise task-oriented labels and actionable error messages verified.
    - Functional icons, accessibility indicators (`aria-label`, `2px` focus rings, `>=4.5:1` contrast), and clear visual hierarchy retained.

---

## 4. Blockers & Prerequisites

- **No Technical Blockers Identified:** Existing Vite + Tailwind CSS + React 18 + Lucide stack supports every planned change without adding dependencies or modifying backend APIs.
- **Note on Impeccable CLI in Sandboxed Terminals:** Running `.agent/skills/impeccable/scripts/impeccable.cmd` requires host cache/network access outside the workspace sandbox (`%USERPROFILE%\.impeccable`) or setting `IMPECCABLE_HOME` to a writable directory; plan verification commands accordingly.
