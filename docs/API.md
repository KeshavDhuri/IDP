# REST API Reference

Base prefix: `/api/v1` (except root probes `/`, `/health`, `/status`).  
Interactive OpenAPI / Swagger UI is served at `/docs` and `/redoc` (schema at `/openapi.json`) only when `DEBUG=True` (automatically disabled when `APP_ENV=production`).

---

## Authentication, Security & Conventions

- **Bearer JWT (`HS256`):** Include `Authorization: Bearer <access_token>` on all protected routes. Tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (`1440` minutes by default) and strictly require `"type": "access_token"`.
- **Standard Error Envelope:**
  ```json
  {
    "success": false,
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Uploaded file is empty (0 bytes)."
    }
  }
  ```
- **Rate Limits (`RATE_LIMIT_ENABLED=True`, 60-second sliding window):**
  - Auth endpoints (`register`, `login`): `60 req/min` per client IP.
  - Write/processing endpoints (`upload`, `bulk`, `extract`, `jobs_submit`): `120 req/min` per user/IP.
  - Search (`GET /api/v1/documents`): `240 req/min` per user/IP.
  - Exports (`POST /api/v1/exports`, `GET /api/v1/reports/export`, `GET /api/v1/documents/{id}/export`): `60 req/min` per user/IP.
- **Request Headers:** Every response includes `X-Request-ID`, `X-Process-Time-MS`, and strict security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`).

---

## 1. System & Health Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/` | Public | Root metadata (`message`, `environment`, `version`, `docs_url`, `health_check`, `status_check`, `api_v1_prefix`). |
| `GET` | `/health` | Public | Liveness/readiness check returning DB, Tesseract OCR, and AI activation flags. |
| `GET` | `/status` | Public | Detailed sanitized runtime, database target, storage bounds, worker, AI locality, and CORS settings. |
| `GET` | `/api/v1/system/health` | Public | API-prefixed alias of `/health` (used by Nginx same-origin proxy). |
| `GET` | `/api/v1/system/status` | Public | API-prefixed alias of `/status`. |

**Sample `GET /health` Response (`200 OK`):**
```json
{
  "status": "healthy",
  "service": "Intelligent Document Processing System",
  "version": "1.0.0",
  "environment": "production",
  "database": "MySQL",
  "database_connected": true,
  "database_target": "MySQL",
  "ocr_available": true,
  "ai_enabled": true,
  "timestamp": "2026-12-05T08:58:12+00:00"
}
```

---

## 2. Authentication Endpoints (`/api/v1/auth`)

| Method | Path | Auth | Status | Body / Response |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Public (IP rate-limited) | `201` | Body: `{ email, password (8..128), full_name? }` -> `UserResponse`. |
| `POST` | `/api/v1/auth/login` | Public (IP rate-limited) | `200` | JSON `{ email, password }` or OAuth2 form (`username`, `password`) -> `{ access_token, token_type: "bearer", expires_in }`. |
| `GET` | `/api/v1/auth/me` | Bearer JWT | `200` | Current `UserResponse` (`id`, `email`, `full_name`, `is_active`, `created_at`, `updated_at`). |

---

## 3. Document Repository & File Endpoints (`/api/v1/documents`)

All document endpoints enforce `user_id` tenant ownership checks (`404 Not Found` if missing or owned by another account).

| Method | Path | Auth | Status | Parameters / Response |
|---|---|---|---|---|
| `POST` | `/api/v1/documents/upload` | Bearer | `201` | Multipart `file` (PDF, PNG, JPEG; `<= 25 MB`; extension + magic-byte checked) -> `DocumentResponse`. |
| `GET` | `/api/v1/documents` | Bearer | `200` | Filterable list/search (`search`, `search_scope`, `document_type`, `status`, `file_format`, `date_from`/`to`, `confidence_min`/`max`, `needs_review`, `workflow_status`, `assigned_queue`, `archived=active\|archived\|all`, `sort_by`, `sort_order`, `skip`, `limit<=100`) -> `DocumentListResponse`. |
| `POST` | `/api/v1/documents/bulk` | Bearer | `200` | Body `{ action: "process\|retry\|route\|archive\|restore\|delete", document_ids: int[], extraction_mode?, force_reprocess?, confirm_delete? }` -> partial-success `BulkDocumentActionResponse`. |
| `GET` | `/api/v1/documents/{document_id}` | Bearer | `200` | Full `DocumentResponse` including `effective_name`, classification, workflow, and job summaries. |
| `PATCH` | `/api/v1/documents/{document_id}` | Bearer | `200` | Rename: `{ display_name (1..255) }` -> `DocumentResponse`. |
| `POST` | `/api/v1/documents/{document_id}/archive` | Bearer | `200` | Soft-archives document (`is_archived=true`) -> `DocumentResponse`. |
| `POST` | `/api/v1/documents/{document_id}/restore` | Bearer | `200` | Restores archived document (`is_archived=false`) -> `DocumentResponse`. |
| `DELETE` | `/api/v1/documents/{document_id}` | Bearer | `200` | Blocked (`409`) if active job running; else removes DB rows and unlinks file -> `{ document_id, deleted, file_deleted, cleanup_status, message }`. |
| `GET` | `/api/v1/documents/{document_id}/file` | Bearer | `200` | Streams source document binary (`FileResponse`, `X-Content-Type-Options: nosniff`). |
| `GET` | `/api/v1/documents/{document_id}/export` | Bearer | `200` | Single-document export (`format=csv\|json\|xlsx`, filter & privacy flags) with `X-Export-*` headers. |

**Sample `GET /api/v1/documents?search=Summit` Response Snippet (`200 OK`):**
```json
{
  "total": 1,
  "skip": 0,
  "limit": 25,
  "has_more": false,
  "documents": [
    {
      "id": 6,
      "filename": "invoice_01_standard.pdf",
      "display_name": null,
      "effective_name": "invoice_01_standard.pdf",
      "file_size": 3379,
      "mime_type": "application/pdf",
      "status": "completed",
      "document_type": "invoice",
      "classification_confidence": 0.99,
      "workflow_status": "approved",
      "assigned_queue": "Invoice Processing",
      "fields_count": 13,
      "search_match": {
        "matched_location": "fields",
        "matched_field_name": "vendor_name",
        "snippet": "vendor_name: Summit Cloud Infrastructure Inc.",
        "source_page": 1
      }
    }
  ]
}
```

---

## 4. Background Processing Jobs (`/api/v1/documents/*/jobs` & `/api/v1/jobs`)

| Method | Path | Auth | Status | Parameters / Response |
|---|---|---|---|---|
| `POST` | `/api/v1/documents/{document_id}/jobs` | Bearer | `202` | Body `{ extraction_mode?: "rule_based\|ai\|hybrid", force_reprocess?: false, category? }` -> `ProcessingJobResponse` (`409` on active job or archived doc). |
| `GET` | `/api/v1/documents/{document_id}/jobs` | Bearer | `200` | Document job list & status counts -> `ProcessingJobListResponse`. |
| `GET` | `/api/v1/jobs` | Bearer | `200` | Global account job queue (`status`, `document_id`, `skip`, `limit<=200`). |
| `GET` | `/api/v1/jobs/{job_id}` | Bearer | `200` | Detailed job record including stage progress & worker attempt metadata. |
| `POST` | `/api/v1/jobs/{job_id}/retry` | Bearer | `200` | Re-queues `failed` or `cancelled` job, extending `max_attempts` if exhausted. |
| `POST` | `/api/v1/jobs/{job_id}/cancel` | Bearer | `200` | Cancels `queued` job or requests cooperative abort on `running` job (`cancelling`). |
| `GET` | `/api/v1/jobs/{job_id}/history` | Bearer | `200` | Per-attempt ordered stage execution logs (`ProcessingJobHistoryResponse`). |

---

## 5. Text Extraction, Structured Fields, Classification & Human Review

| Method | Path | Auth | Status | Parameters / Response |
|---|---|---|---|---|
| `POST` | `/api/v1/documents/{document_id}/process` | Bearer | `200` | Direct synchronous text extraction (`pymupdf` / `pymupdf+tesseract` / `tesseract`) -> `ProcessDocumentResponse`. |
| `GET` | `/api/v1/documents/{document_id}/extraction` | Bearer | `200` | Stored `raw_text`, `extraction_method`, and `processing_time_ms` -> `ExtractionResponse`. |
| `POST` | `/api/v1/documents/{document_id}/extract` | Bearer | `200` | Direct structured extraction (`category?`, `mode?`) -> `ExtractFieldsResponse` (`executed_mode`, `ai_invoked`, `warnings`, `fields`). |
| `GET` | `/api/v1/documents/{document_id}/fields` | Bearer | `200` | All persisted fields (`scalar` and `structured_value` tables, sensitive masked) -> `DocumentFieldsResponse`. |
| `PATCH` | `/api/v1/documents/{document_id}/fields/{field_id}` | Bearer | `200` | Edit field (`{ field_value?, structured_value? }`); validates domain types, marks `is_edited=true`, syncs workflow. |
| `POST` | `/api/v1/documents/{document_id}/fields/{field_id}/approve` | Bearer | `200` | Marks field `is_validated=true` (`"Approved by reviewer"`) and syncs workflow approval if clean. |
| `POST` | `/api/v1/documents/{document_id}/classify` | Bearer | `200` | Runs classification (`force: bool = false`, respects manual review unless forced) -> `ClassificationResponse`. |
| `GET` | `/api/v1/documents/{document_id}/classification` | Bearer | `200` | Stored category, predicted category, confidence, matched keywords, and rationale. |
| `PATCH` | `/api/v1/documents/{document_id}/classification` | Bearer | `200` | Manual category override/verification (`{ document_type?, classification_reason? }`); sets `is_manually_reviewed=true`. |

---

## 6. Workflows (`/api/v1/documents/*/workflow` & `/api/v1/workflows`)

| Method | Path | Auth | Status | Parameters / Response |
|---|---|---|---|---|
| `POST` | `/api/v1/documents/{document_id}/workflow/execute` | Bearer | `200` | Runs rule-based queue router (`force: bool = false`, protects manual/approved decisions). |
| `GET` | `/api/v1/documents/{document_id}/workflow` | Bearer | `200` | Current `workflow_status`, `assigned_queue`, rationale, and reviewer metadata. |
| `PATCH` | `/api/v1/documents/{document_id}/workflow` | Bearer | `200` | Transition status (`approved`, `rejected`, `completed`, `awaiting_review`, `processing`), queue, and reason. |
| `GET` | `/api/v1/documents/{document_id}/workflow/history` | Bearer | `200` | Chronological `workflow_history` audit trail for document. |
| `GET` | `/api/v1/workflows` | Bearer | `200` | Filter workflows across queues (`workflow_status`, `assigned_queue`, `skip`, `limit<=200`). |
| `GET` | `/api/v1/workflows/queues` | Bearer | `200` | Aggregate counts across statuses and active queues (`WorkflowQueuesSummaryResponse`). |

---

## 7. Analytics, Operational Reports & Batch Structured Exports

### Analytics & Reports (`/api/v1/analytics` & `/api/v1/reports`)
All analytics endpoints accept `range=today|7d|30d|90d|custom|all`, `start_date`, `end_date`.

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/analytics/overview` | Bearer | `200` | Combined repository KPI overview (`documents`, `processing`, `classification`, `workflows`, `reviews`). |
| `GET` | `/api/v1/analytics/documents` | Bearer | `200` | Repository totals, categories, workflow statuses, and queues. |
| `GET` | `/api/v1/analytics/processing` | Bearer | `200` | Processing attempts, success/failure rates, latency, Native vs OCR breakdown, trends. |
| `GET` | `/api/v1/analytics/classification` | Bearer | `200` | Avg confidence, threshold buckets, overrides, category distributions. |
| `GET` | `/api/v1/analytics/workflows` | Bearer | `200` | Wait times, completion averages, queue bottlenecks (`avg_age`). |
| `GET` | `/api/v1/analytics/reviews` | Bearer | `200` | Fields approved/edited, document review counts, common validation failures. |
| `GET` | `/api/v1/analytics/trends` | Bearer | `200` | Unified daily time series (`uploads`, `processing_completed`, `workflows_completed`). |
| `GET` | `/api/v1/reports/export` | Bearer | `200` | Download summary report (`format=csv\|pdf`, `report_type=inventory\|processing\|classification\|workflows\|reviews`). |

### Structured Data Exports (`/api/v1/exports`)

| Method | Path | Auth | Status | Parameters / Response |
|---|---|---|---|---|
| `GET` | `/api/v1/exports/capabilities` | Bearer | `200` | Supported formats, scopes, limits (`max_documents`, `max_records`), and schema category fields. |
| `GET` | `/api/v1/exports/history` | Bearer | `200` | Paginated `export_history` audit records (`skip`, `limit<=100`). |
| `POST` | `/api/v1/exports` | Bearer | `200` | Body `{ format: "csv\|json\|xlsx", scope: "single\|selected\|filtered\|category", document_id?, document_ids?, category?, filters?, options? }`. Streams download with `X-Export-Id`, `X-Export-Document-Count`, `X-Export-Record-Count`, `X-Export-Omitted-Count`, `X-Export-Warning-Count`. |

**Sample `POST /api/v1/exports` Request (`200 OK`):**
```json
{
  "format": "xlsx",
  "scope": "filtered",
  "options": {
    "approved_only": false,
    "completed_workflows_only": false,
    "validated_fields_only": false,
    "exclude_fields_needing_review": false,
    "include_confidence": true,
    "include_workflow": true,
    "include_evidence": false,
    "include_archived": false
  }
}
```
