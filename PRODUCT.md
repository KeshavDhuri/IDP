# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Operations Reviewers:** Back-office and operations staff who upload incoming documents, monitor OCR/AI processing, inspect extracted fields and confidence scores, override classifications or values when needed, and complete approval workflows.
- **Admins & Team Leads:** Leads and administrators who oversee processing throughput, review analytics and audit trails, manage system settings, and export verified data.

## Product Purpose

An Intelligent Document Processing (IDP) web application that turns unstructured documents into structured, verified, and exportable records. Success means accurate extraction with transparent confidence scoring, clear human-in-the-loop review and approval, and safe, audit-ready exports without external cloud dependencies.

## Positioning

Local-first, self-hosted IDP combining deterministic OCR (Tesseract) with optional local AI (Ollama), per-field confidence scoring, automatic PII masking, formula-injection-safe exports, and full human-in-the-loop review and approval workflows.

## Operating Context

- **Core Workflows:** Document upload (`UploadPage`), live processing pipeline & raw text inspection (`ProcessingPage`), document library with search/filters (`DocumentsPage`), document detail review with preview, classification override, extraction fields, and approval workflow (`DocumentDetailsPage`), analytics & reporting (`AnalyticsPage`), and settings (`SettingsPage`).
- **Deployment Modes:** Supports both Docker Compose stack and native local startup (FastAPI + MySQL 8 + React/Vite + Tesseract + optional Ollama).

## Capabilities and Constraints

- **Stack & Architecture:** React 18 + Vite + Tailwind CSS frontend; FastAPI + MySQL 8 + durable background worker backend. Preserve existing API contracts, database schemas, authentication, authorization, and document-processing pipelines.
- **Privacy & Security:** Local-first execution with AI disabled by default (optional `.env.ollama`); PII masking on sensitive fields; formula-injection-safe CSV/JSON exports.
- **Compatibility & Quality:** Preserve all existing functionality, automated tests (backend & frontend), Docker deployment, and native startup compatibility. Avoid unnecessary dependencies or architectural rewrites.
- **Verification:** Verify UI changes using Playwright MCP and manual Impeccable detection (`.agent/skills/impeccable/scripts/impeccable detect`).

## Brand Commitments

- **UI Direction (User-Confirmed Constraint):** Maintain a professional, distinctive, data-first enterprise UI. Avoid generic AI-generated aesthetics.

## Evidence on Hand

- Existing runnable web application at the repository root (`frontend/` and `backend/`).
- Do not fabricate customer testimonials, external benchmarks, pricing, or deployment claims.

## Product Principles

1. **Human-in-the-Loop Clarity:** Surface OCR/AI confidence, raw text, and document previews side-by-side so reviewers can verify and override with minimal friction.
2. **Local-First Privacy:** Keep document processing, optional AI inference, PII masking, and exports self-contained and safe by default.
3. **Data-First Enterprise Discipline:** Prioritize scannable tables, clear status/workflow states, and dense-yet-legible operational views over decorative fluff.
4. **Non-Destructive Evolution:** Preserve existing APIs, schemas, auth, tests, and dual Docker/native startup compatibility across all improvements.

## Accessibility & Inclusion

- Preserve existing accessibility and responsive web support across desktop, tablet, and mobile viewports (320px+).
