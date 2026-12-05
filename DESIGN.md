# Design System — Intelligent Document Processing (IDP) Platform

<!-- impeccable:design-schema 1 -->

## 1. Visual World & Identity

- **Surface Mode:** `Operate` — reviewers and administrators spend sustained sessions verifying extracted financial, identity, legal, and academic records against source scans. The interface must recede behind the document and extracted data.
- **Approved Visual Direction — Concept 4: "Modern Archival Workspace":** Warm archival ivory (`#FBF9F5`), stone (`#F3EFE6`), deep charcoal (`#1C1917`), and restrained terracotta accents (`#9A3412`), paired with flat `1px` structural borders, editorial serif major headings, integrated hairline KPI ledgers, and a compact horizontal navigation bar that maximizes document-review width.
- **Core Tenets:**
  1. **Full-Height Side-by-Side Proofing:** On desktop (`lg+`), `DocumentDetailsPage` uses a full-height split-pane workspace where source document inspection (`Canvas | Raw OCR | Pipeline Specs`) and structured review (`Classification Override | Extraction Fields`) scroll independently.
  2. **Flat Structural Hierarchy:** Replace nested cards, glow shadows, and decorative gradients with spacing, serif/sans typographic contrast, subtle tonal surface steps, and `1px` rules.
  3. **Precision Tabular Data & Confidence Separation:** Use `Fira Code` (`tabular-nums`) for IDs, amounts, confidence percentages, byte sizes, and timestamps. Never conflate extraction confidence percentages (`>= 85%`, `70–84%`, `< 70%`) with workflow approval status (`Processing`, `Awaiting Review`, `Approved`, `Rejected`).
  4. **Local-First Resilience:** Self-hosted `Fira Sans` & `Fira Code` WOFF2 fonts with offline system fallbacks, zero runtime CDN requests, and responsive support from `320px` through `1440px+`.

---

## 2. Typography, Colours, Spacing & Design Tokens

### 2.1 Typography

Replace the overused `Inter` / `JetBrains Mono` pairing with locally hosted **Fira Sans + Fira Code** (`frontend/src/assets/fonts/*.woff2`, SIL Open Font License) paired with system fallbacks — zero runtime CDN requests so offline Docker and native deployments stay fast and crisp:

- **Major Headings (`--font-serif`, `h1` / `h2` only):** `Georgia, Cambria, "Times New Roman", serif` — reserved strictly for major editorial page/login headings (`Login`, `Dashboard`, `Documents`, `Document Review`).
- **Operational UI, Controls & Labels (`--font-sans`):** `'Fira Sans', 'Segoe UI', system-ui, -apple-system, sans-serif`
- **Technical Values, IDs, Amounts, Confidence % & Code (`--font-mono`):** `'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`
- **Scale Rules (`Operate` Mode — Fixed `rem` Scale, 1.15–1.2 Ratio):**
  - Page Title (`h1`): `1.25rem` (`20px`), weight `600`, tracking `-0.015em`, line-height `1.3`
  - Section Heading (`h2`): `1rem` (`16px`), weight `600`, tracking `-0.01em`, line-height `1.35`
  - Card / Panel Title (`h3`): `0.875rem` (`14px`), weight `600`, line-height `1.4`
  - Body / Table Cell / Form Value: `0.8125rem`–`0.875rem` (`13px`–`14px`), weight `400`–`500`, line-height `1.5`
  - Field Label / Table Header / Metadata: `0.75rem` (`12px`), weight `500`–`600` (uppercase headers `tracking-wider` at `11px`–`12px`)
  - **Minimum Legible Size Floor:** Do not use `text-[9px]` or `text-[10px]` for readable labels or table metadata; minimum interactive/metadata text size is `0.75rem` (`12px`, or `11px` only for compact uppercase table headers with high contrast).
  - **Numeric Alignment:** Apply `font-variant-numeric: tabular-nums` on all KPI numbers, currency totals, confidence percentages, byte sizes, job durations, and timestamps.

### 2.2 Colour Tokens (Dark-Safe Incremental Default -> Light-First in UI.6)

Implement tokens as CSS custom properties in `frontend/src/index.css` and map them in `frontend/tailwind.config.js`. **Migration rule:** preserve `'dark'` as the initial default theme during `UI.1`–`UI.5` while legacy surfaces still contain dark utility classes; activate `'light'` as the default in `UI.6` once all affected surfaces use semantic tokens and pass verification.

| Semantic Token | Light Value (Target Default) | Dark Operator Value (`html.dark`) | Usage & WCAG AA Notes |
|---|---|---|---|
| `--bg-canvas` | `#FBF9F5` | `#141210` | Warm archival ivory / warm charcoal viewport ground |
| `--bg-shell` | `#F3EFE6` | `#191614` | Top workspace bar, mobile drawer, paper tray |
| `--bg-surface` | `#FFFFFF` | `#1F1C19` | Primary panels, KPI ledger, document tables |
| `--bg-surface-subtle` | `#F7F4EC` | `#282420` | Table headers, alternating strips, toolbar wells |
| `--bg-surface-hover` | `#EFEAE0` | `#312C27` | Row hover, interactive list hover |
| `--border-default` | `#D6CEC0` | `#3D3630` | `1px` structural hairline dividers |
| `--border-strong` | `#78716C` | `#78716C` | Interactive control borders, checkboxes, active tab underlines (`4.80:1` light / `3.53:1` dark, >= 3:1 WCAG AA non-text) |
| `--text-primary` | `#1C1917` | `#F5F2EB` | Headings, primary values (`17.49:1` light / `15.17:1` dark) |
| `--text-secondary` | `#44403C` | `#D6CEC0` | Body labels, table text (`9.77:1` light / `11.97:1` dark) |
| `--text-muted` | `#57534E` | `#A8A29E` | Helper text, timestamps, placeholders (`7.63:1` light / `6.72:1` dark, >= 4.5:1) |
| `--accent-primary` | `#9A3412` | `#F97316` | Restrained terracotta primary CTA (`#9A3412` w/ `#FFFFFF` `7.31:1`; `#F97316` w/ `#1C1917` `6.24:1`) |
| `--accent-primary-hover` | `#7C2D12` | `#FB923C` | Primary CTA hover |
| `--accent-secondary` | `#9A3412` | `#FB923C` | Active focus ring (`2px`), active step/tab accent (`7.31:1` light / `7.49:1` dark) |
| `--status-success` | `#166534` (`bg #F0FDF4`) | `#4ADE80` (`bg rgba(22,163,74,0.14)`) | Completed, Validated, Approved, `>= 85%` confidence |
| `--status-warning` | `#B45309` (`bg #FFFBEB`) | `#FBBF24` (`bg rgba(217,119,6,0.14)`) | Review Needed, Retrying, `< 70%` confidence (matches `DEFAULT_CONFIDENCE_THRESHOLD=0.70`) |
| `--status-danger` | `#B91C1C` (`bg #FEF2F2`) | `#F87171` (`bg rgba(220,38,38,0.14)`) | Failed, Rejected, Destructive actions |
| `--status-info` | `#1E3A5F` (`bg #EFF6FF`) | `#60A5FA` (`bg rgba(59,130,246,0.14)`) | Running, Processing, `70–84%` confidence, Rule-based metadata |

### 2.3 Spacing, Radii & Elevation

- **Base Grid:** `4px` unit (`4, 8, 12, 16, 20, 24, 32`).
- **Component Density:**
  - Compact table row padding: `py-2.5 px-3` (reduces bloated `72px+` rows to scannable `44px–52px` single/two-line rows).
  - Panel padding: `p-4` (`16px`) for operational widgets, `p-5` (`20px`) for primary containers.
  - Section gap: `space-y-4` or `gap-4` (`16px`) inside workspaces; `space-y-5` (`20px`) between page sections.
- **Border Radius (Disciplined Sharpness):**
  - Inputs, buttons, table toolbars, badges: `rounded-md` (`6px`).
  - Cards, panels, modals: `rounded-lg` (`8px`).
  - Status dots only: `rounded-full`. Avoid `rounded-2xl` pill-card bloat on operational panels.
- **Elevation:** Prefer `border` + tonal contrast over drop shadows. Reserve `shadow-md` strictly for floating overlays (`Modal`, dropdown menus, toast notifications).

---

## 3. Navigation & Application Shell

- **Compact Horizontal Navigation Bar (`h-14` / `54px`, Desktop `lg+`):**
  - Replaces the persistent left sidebar on desktop to maximize horizontal width for side-by-side document review and dense repository tables.
  - **Dynamic Workspace Routes Only (No Hardcoded Prototype Links):** Brand link -> `/dashboard`; nav links: `Dashboard` (`/dashboard`), `Documents` (`/documents`), `Upload` (`/upload`), `Processing & Queue` (`/processing`), `Analytics` (`/analytics`), `Settings` (`/settings`).
  - **Right Controls (`lg+`):** Subtle `Engine Ready` health indicator, Light/Dark theme toggle (`aria-label`), primary `Upload` CTA, and `Sign Out`.
- **Responsive Mobile Topbar & Slide-Over Drawer (`<lg`, including `320px`–`390px`):**
  - Fix mobile topbar overlap by showing strictly **Menu button + compact brand mark (`IDP`) + Upload CTA** on narrow mobile (`<sm`), with **Engine Health status and Sign Out** accessible cleanly inside the top of the mobile slide-over drawer (and shown inline on `sm+` / `md+`!).
  - Single canonical `<h1>` per page (no duplicate `Topbar` + page `<h2>` headings).
- **Keyboard & Command Ergonomics:**
  - Every icon-only button (`Open navigation`, `Close navigation`, `Toggle theme`, `Close dialog`, `Back to documents`) carries an explicit `aria-label` and visible `2px` terracotta/focus ring.

---

## 4. Dashboard & Document Tables

### 4.1 Dashboard (`/dashboard`) — Editorial Brief, Trends & Review Triage

- **Integrated Joined-Cell KPI Ledger:** Single horizontal 4-cell bordered ledger (`Total Documents`, `Processing Success`, `Awaiting Approval`, `Classified Docs`) using serif/tabular numerals with optional `CountUp` animation (`prefers-reduced-motion` safe).
- **Operational Trends & Activity Preserved:** Retain real **Recent Processing Trends** (30d completions vs failures) and **Live Review Queue Workload** (`AnimatedList` triage feed) alongside the full-width **Recent Documents** table (compact rows displaying `Category & Confidence %` separately from `Workflow Approval Status`, unclipped `Review` CTA).
- **Remove Hero Marketing Banner & Dashboard Dropzone Bloat:** Keep a crisp editorial `<h1>` header + `Open Repository` / `Upload` actions; `Pipeline Capabilities` live on `/settings`.

### 4.2 Document Repository (`/documents`) — High-Density Scannable Ledger

- **Unified Filter Toolbar:** Single cohesive bar (`Search input` + `Scope select` + `Archive segmented toggle` + `Filters popover/drawer trigger` + `Export` + `Refresh`). Shorten the search placeholder so it never truncates (`"Search filenames, OCR text, or field:value..."`).
- **Streamlined `DocumentRow` (Max 2 Status Indicators per Cell, Overflow Menu for Secondary Actions):**
  - **Column 1:** Checkbox (`Select document <name>`)
  - **Column 2 (`Document`):** File icon + clickable filename link (`font-medium`) + single crisp metadata subline (`#ID · Method · N fields · N review flagged`).
  - **Column 3 (`Classification`):** Inline category text/tag + compact confidence meter (`99%`) + subtle review dot when `classification_needs_review`.
  - **Column 4 (`Size`):** Right-aligned `tabular-nums` (`3.3 KB`).
  - **Column 5 (`Processing & Workflow`):** Primary status indicator + single compact workflow queue/state label (replacing 4 stacked rounded pills).
  - **Column 6 (`Ingested`):** Compact formatted date (`tabular-nums`).
  - **Column 7 (`Actions`):** Primary contextual action (`Review` / `Process`) + compact icon actions or accessible `More Actions` menu (`Re-classify`, `Extract`, `Re-route`, `Rename`, `Archive`, `Delete`) so rows stay `<= 56px` tall and never wrap into multi-row button grids.
- **Sticky Bulk Action Bar:** When `selectedIds.length > 0`, show a crisp contextual action bar above the table without shifting page headers.

---

## 5. Document Preview & Extraction Review Workspace (`/documents/:id`)

Inspired by `documenso` and `paperless-ngx`:

- **Compact Document Header Strip:**
  - Back link (`aria-label="Back to documents"`), document filename (`h2`), `#ID`, single composite status/workflow pill, and **at most 2 primary buttons** (`Re-extract` / `Approve Workflow` or `Run Unified Job`) + an `Actions` dropdown (`Re-classify`, `Export`, `Rename`, `Archive`, `Delete`, `Refresh`) so 8 buttons no longer wrap across two rows.
- **Full-Height Independent Split-Pane Workspace (`lg:h-[calc(100vh-132px)]`, `lg:grid-cols-12` — 6 cols Source / 6 cols Review):**
  - **Top 6-Stage `Stepper` Bar:** Interactive pipeline execution stepper (`Validated` -> `Text/OCR` -> `Layout` -> `Classified` -> `Extracted` -> `Review`) showing timing/summary details on demand.
  - **Left Pane (`overflow-y-auto` independent scroll):** Persistent `Document Canvas` (`DocumentPreview` PDF/image mounted on warm archival tray) with a compact top switcher (`Document Canvas` | `Raw OCR Text` | `Pipeline & Specs`).
  - **Right Pane (`overflow-y-auto` independent scroll):** Flattened `Classification & Routing` override bar + `Workflow Approval` controls (`Approve Workflow` / `Reject` / queue assignment) above `Structured Fields & Verification` (`ExtractionPanel` with `All`, `Review Needed`, `Edited`, `Approved` filters, inline edit/save/approve, masked `is_sensitive` badge `**********0001`, and provenance snippet toggle).
- **Tablet & Mobile (`<lg`, `320px–1023px`):**
  - Use the horizontal scrollable `Tabs` strip (`Fields`, `Canvas`, `Raw Text`, `Classification & Workflow`, `Pipeline`) — preserving the `DEF-18-18` `w-full max-w-full overflow-x-auto` fix so tabs never overflow the viewport at `320px`, `375px`, or `390px`.

---

## 6. Forms, Status Indicators & Interaction States

- **Lightweight Native Motion Primitives:**
  - `Stepper`, `FadeContent`, `CountUp`, and `AnimatedList` are implemented natively in `frontend/src/components/ui/` using `React 18` + `Tailwind 3.4` + `lucide-react` (`requestAnimationFrame` / CSS transitions / `IntersectionObserver`) with explicit `prefers-reduced-motion: reduce` bypass and zero external dependencies.
- **Evaluation of Existing Dependencies (`frontend/package.json`):**
  - Current packages: `react@18.3.1`, `react-router-dom@7.18.3`, `axios@1.7.9`, `clsx@2.1.1`, `tailwind-merge@2.6.0`, `lucide-react@0.469.0`, `tailwindcss@3.4.17`.
  - **Decision:** Zero new dependencies needed. Existing `clsx`, `tailwind-merge`, and `lucide-react` cover all primitives (`Button`, `Input`, `Card`, `Badge`, `Tabs`, `Modal`, `ActionMenu`, `Skeleton`, `Stepper`, `FadeContent`, `CountUp`) with zero license risk and offline reliability.
- **Form Controls (`Input`, `Select`, `LoginPage`):**
  - Explicit `<label htmlFor>` on every input (`autocomplete="email"`, `autocomplete="current-password"` on `LoginPage` to fix browser verbose DOM warnings).
  - Placeholder contrast >= 4.5:1 (`--text-muted`).
  - Inline validation errors using `role="alert"` and `extractApiErrorMessage` / `extractApiErrorMessageAsync` (`DEF-18-17` preserved).
- **Status Vocabulary (Consistent Across All Screens):**
  - Never use pure color alone: pair status dot/icon + crisp label (`Completed`, `Processing`, `Awaiting Review`, `Failed`).
  - Confidence thresholds (preserved domain logic): High (`>= 85%` green), Moderate (`70–84%` info/brand), Low (`< 70%` amber/warning, matching `DEFAULT_CONFIDENCE_THRESHOLD=0.70` and `ConfidenceIndicator.jsx`).
- **Interactive States:**
  - Every clickable control defines `default`, `hover`, `focus-visible` (`2px solid var(--accent-secondary)` with `2px` offset), `active`, `disabled`, and `loading` states.
  - Skeleton rows/cards (`Skeleton.jsx`) replace centered full-screen spinners on data fetches (`DocumentsPage`, `DocumentDetailsPage`, `AnalyticsPage`).
  - Transitions capped at `150ms–200ms` and wrapped in `motion-safe:` / `@media (prefers-reduced-motion: reduce)` guards.

---

## 7. Responsive Layouts & Accessibility

- **Verified Breakpoints:** `320px` (narrow mobile), `375px`/`390px` (standard mobile), `768px` (tablet), `1024px` (collapsed/split workspace), `1440px` (wide desktop).
- **Touch Targets:** Minimum `36px x 36px` (desktop compact) and `44px x 44px` on `<md` touch buttons, with >= `8px` spacing between adjacent row/pagination controls.
- **Accessible Icon Buttons:** Every icon-only button (`Sidebar` close, `Topbar` hamburger, `DocumentDetailsPage` back link, `Modal` close, `DocumentRow` quick actions) MUST carry a descriptive `aria-label` and `title`.
- **Landmark & Heading Hierarchy:** Exactly one `<main>`, `<aside>` (`aria-label="Primary navigation"`), `<header>`, and logical `h1 -> h2 -> h3` outline with no skipped levels.
- **Dialog Accessibility:** `Modal` uses `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, focus trap / return-focus on close, and `Escape` dismissal.
- **HTML & Contrast Parity:** Update `frontend/index.html` body defaults to match CSS variables so initial paint never flashes mismatched light/dark surfaces.

---

## 8. Explicit Anti-AI-Aesthetic Policy & Anti-Patterns

All UI work must enforce the following non-negotiable policy:

- **No decorative gradients, glows, or glassmorphism:** Use flat tonal surfaces, `1px` structural borders, and crisp ink contrast; never use `bg-gradient-*`, `backdrop-blur` on cards, or colored glow shadows.
- **No excessive pill badges:** Retain meaningful status indicators (processing state, confidence tier, workflow approval), but eliminate stacked pill soup in table rows, headers, and panels.
- **No fake macOS or browser window chrome:** Never wrap previews, code blocks, or panels in decorative traffic-light dots or mock browser frames.
- **No decorative sparkle, rocket, or lightning icons or unnecessary icon tiles:** Remove `Sparkles`, `Zap`, `Rocket`, and `48x48`/`36x36` rounded-square `icon-tile-stack` containers.
- **No redundant nested cards, floating animations, or repetitive feature grids:** Flatten `Card`-inside-`Card` hierarchies (`LoginPage`, `DocumentDetailsPage`, `DashboardPage` `Pipeline Capabilities` grid) using spacing, typography, and `1px` dividers; never add floating/bouncing idle animations.
- **No decorative background grids or dot patterns:** Keep canvas and shell backgrounds clean and distraction-free.
- **No generic AI marketing copy, buzzwords, fabricated claims, or redundant descriptions:** Remove hero taglines (e.g., *"High-throughput deterministic document extraction..."*), promotional badges, and duplicate page subtitles.
- **Use concise, task-oriented labels and actionable error messages:** Label controls by the exact user action (`Review`, `Extract`, `Approve`, `Save`) and surface clear, actionable error messages via `extractApiErrorMessage` / `extractApiErrorMessageAsync`.
- **Retain functional icons, accessibility indicators, and meaningful visual hierarchy:** Keep icons that clarify navigation, file types, validation states, or interactive controls, paired with `aria-label`, visible `2px` focus rings, and clear `h1 -> h2 -> h3` structure.

### Additional Constraints
- **No Generic AI SaaS Palette:** Do not reintroduce `#090d16` dark slate + `#6366f1` indigo accents or `Inter` font defaults.
- **No GPLv3 Code Copying:** Draw UX/layout inspiration from `paperless-ngx` only; never copy its source files or templates.
- **No Regressions to Security/Domain Logic:** Never alter PII masking display (`MAT-14`), inert rendering of formula/prompt injection strings (`MAT-15`), `extractApiErrorMessage` (`DEF-18-17`), or responsive tab scrollability (`DEF-18-18`).
