# Portfolio & Engineering Case Study

---

## Project Overview

**Intelligent Document Processing (IDP) Platform** is a self-hosted, multi-user web platform that transforms unstructured PDFs, scans, and photos into validated, queryable business records and audit-ready workflows—without mandatory third-party cloud LLM dependencies.

Built across 20 structured engineering phases, it combines deterministic rule/regex extractors, PyMuPDF native text extraction, Tesseract OCR (`eng` + `osd`), selective local Ollama AI enrichment (`qwen2.5:3b`), human-in-the-loop review preservation, durable MySQL-backed background job queues, analytics, and multi-format data exports inside a custom archival React workspace.

---

## Resume Bullets (Evidence-Backed)

- Engineered a full-stack Intelligent Document Processing platform (`FastAPI`, `MySQL 8`, `React 18`, `Docker`) supporting 8 document categories with **100% classification accuracy (macro-F1 1.0000) on 26 native PDFs** and **95.8% accuracy / 0.0001 mean CER across 24 Tesseract OCR fixtures**.
- Designed a **Hybrid AI orchestrator** (`PyMuPDF + rule extractors + selective local Ollama qwen2.5:3b`) that cut prompt token consumption by **82.7%** and reduced human review flags from **62.5% (`AI-only`) to 4.17% (`Hybrid`)** on unseen held-out documents while preserving **98.89%** evidence grounding.
- Built a durable DB-leased asynchronous job runner (`FOR UPDATE SKIP LOCKED`, `10s` heartbeats, `120s` lease timeouts, pre-commit InnoDB fencing, exponential backoff retries, stale lease recovery) ensuring single-active-job-per-document integrity without external broker overhead.
- Implemented defense-in-depth document security: MIME/magic-byte validation, **100% PII masking** (`11/11` sensitive IDs), untainted evidence verification blocking prompt-injection auto-validation (`15%` confidence quarantine), SSRF host/metadata blocks, and CSV/XLSX formula-injection escaping.

---

## Key Architectural Decisions & Trade-Offs

### 1. Selective Hybrid AI vs. All-LLM Extraction
- **Decision:** Run fast deterministic extractors (`~0.8–2 ms`) first and invoke local `qwen2.5:3b` only when core fields, nested tables, academic cues, or validation checks fail (`_analyze_deterministic_gaps`).
- **Trade-Off:** Slightly lower peak recall than running an LLM unconditionally (`90.0%` Hybrid vs. `95.8%` AI-Only on held-out), in exchange for **6x faster mean latency** (`656 ms` vs. `3,766 ms`), **-82.7% prompt tokens**, **98.89% grounding** (vs. `86.77%`), and deterministic resistance against prompt-injection payloads (`HO-EDGE-02`).

### 2. MySQL `FOR UPDATE SKIP LOCKED` Job Queue vs. Redis / Celery
- **Decision:** Implement background queueing, locking (`unique active_lock_key`), heartbeats, retries, and stale lease sweeping directly inside MySQL 8 using SQLAlchemy ORM and `ThreadPoolExecutor`.
- **Trade-Off:** Simpler operational topology (4 services total, zero broker split-brain between DB state and queue state, `~636 MiB` total Docker footprint), at the cost of polling every `1.0s` instead of sub-millisecond pub/sub and lower throughput than dedicated brokers at very high concurrency (`>10k` jobs/min).

### 3. Untainted Evidence Verification for Prompt Injection
- **Decision:** Rather than relying purely on system prompts (which statistical 3B models can still violate on adversarial inputs), `EvidenceVerifier` rejects candidate matches whose enclosing source line contains instruction-override markers (`SYSTEM OVERRIDE`, `Ignore previous instructions`).
- **Trade-Off:** Legitimate text placed on the exact same line as an override command is ignored (`rejection` in `hybrid` mode or `needs_review=True`, `conf=0.15` in `ai` mode), preventing silent auto-validation of injected data (`is_validated=False`).

### 4. Reprocess Snapshot Guard (`PROTECTED_HUMAN_STATUSES`)
- **Decision:** Exclude `is_edited` and human-approved fields from automated overwrite during reprocessing, compute SHA-256 content snapshots before/after pipeline runs, and move previously `approved` workflows back to `awaiting_review` only when underlying data changes.
- **Trade-Off:** Preserves human corrections cleanly while catching upstream OCR/extraction deltas; requires reviewers to re-approve only when extracted facts actually shift.

### 5. Local Concept 4 Design System Without Third-Party Component Registries
- **Decision:** Bundle local SIL-OFL `Fira Sans`/`Fira Code` WOFF2 fonts inside `frontend/src/assets/fonts/` and author accessible primitives (`Modal` focus trap, `ActionMenu`, `Tabs`, `Stepper`, reduced-motion hooks) natively on React 18 + Tailwind 3.4.
- **Trade-Off:** Avoided external UI registry lock-in, React 19 upgrade churn, and runtime Google Fonts CDN calls so air-gapped Docker deployments render identically offline.

---

## Interview Q&A Guide

1. **Q: Why use a single database lock column (`active_lock_key`) instead of checking `status IN ('queued', 'running')` in application code?**  
   *A:* Application-level checks race under concurrent HTTP requests. Combining a `Document` row lock (`FOR UPDATE`) with a database `UNIQUE` constraint on `processing_jobs.active_lock_key = "doc:{id}"` (set to `NULL` on terminal states) enforces single-active-job-per-document at the MySQL constraint layer.

2. **Q: How do you handle split-brain if a worker stalls during GC or CPU load and loses its lease?**  
   *A:* `WorkerRunner` runs a daemon heartbeat extending `lease_expires_at` every `10s`. If a worker misses `120s`, the stale-lease sweeper reclaims the job (`retry_scheduled`). When the stalled worker wakes up, every stage checkpoint and `acquire_lease_fence()` conditional `UPDATE` checks `worker_id` ownership and unexpired `lease_expires_at`, raising `StaleWorkerLeaseError` before committing stale domain mutations.

3. **Q: How did you verify accuracy without overfitting to test fixtures?**  
   *A:* I separated the evaluation into a `50`-fixture development suite and a frozen `24`-fixture held-out suite (`3` per category, locked prior to model/rule runs), and separated `Strict GT Precision` from `Evidence Grounding Rate` (`98.89%` Hybrid on held-out) so grounded extra fields didn't mask real hallucination measurements (`13.23%` unsupported in `AI-only`).

4. **Q: What breaks first if you scale this to production multi-node Kubernetes?**  
   *A:* Two items intentionally documented for single-node scope: (1) sliding-window rate limiting in `core/rate_limit.py` is process-local memory and would need Redis backing across API replicas; (2) local disk storage (`/app/storage/uploads`) would need S3/object storage + external TLS termination in front of Nginx.
