# Database Entity-Relationship Diagram

Verified MySQL 8.0 schema across all 13 SQLAlchemy ORM models (`backend/app/models/*.py`, Alembic head `0008_phase16_exports`).

```mermaid
erDiagram
    users ||--o{ documents : "owns (CASCADE)"
    users ||--o{ document_workflows : "owns (CASCADE)"
    users |o--o{ document_workflows : "reviews via reviewed_by (SET NULL)"
    users |o--o{ workflow_history : "acts via user_id (SET NULL)"
    users ||--o{ processing_jobs : "submits (CASCADE)"
    users ||--o{ document_search_indexes : "scopes (CASCADE)"
    users ||--o{ export_history : "exports (CASCADE)"

    documents ||--o{ document_extractions : "has extractions (CASCADE)"
    documents ||--o{ processing_logs : "records logs (CASCADE)"
    documents ||--o| document_classifications : "unique 1:1 classification (CASCADE)"
    documents ||--o| document_workflows : "unique 1:1 workflow (CASCADE)"
    documents ||--o{ workflow_history : "logs history (CASCADE)"
    documents ||--o{ processing_jobs : "executes jobs (CASCADE)"
    documents ||--o{ processing_job_stages : "records stages (CASCADE)"
    documents ||--o| document_search_indexes : "unique 1:1 search index (CASCADE)"

    document_extractions ||--o{ extracted_fields : "contains fields (CASCADE)"
    document_workflows ||--o{ workflow_history : "tracks transitions (CASCADE)"
    processing_jobs ||--o{ processing_job_stages : "runs attempt stages (CASCADE)"

    users {
        int id PK
        varchar email UK
        varchar hashed_password
        varchar full_name
        bool is_active
        datetime created_at
        datetime updated_at
    }

    documents {
        int id PK
        int user_id FK
        varchar filename
        varchar display_name
        varchar stored_filename UK
        varchar file_path
        bigint file_size
        varchar mime_type
        varchar status
        varchar document_type
        float classification_confidence
        bool is_archived
        datetime archived_at
        datetime created_at
        datetime updated_at
    }

    document_extractions {
        int id PK
        int document_id FK
        mediumtext raw_text
        varchar extraction_method
        float processing_time_ms
        datetime created_at
    }

    extracted_fields {
        int id PK
        int extraction_id FK
        varchar field_name
        varchar field_type
        text field_value
        json structured_value
        text original_value
        float confidence_score
        bool is_validated
        bool is_edited
        varchar validation_message
        int source_page
        text source_snippet
        varchar extraction_method
        bool is_sensitive
        datetime created_at
    }

    processing_logs {
        int id PK
        int document_id FK
        varchar stage
        varchar status
        text message
        float execution_time_ms
        datetime created_at
    }

    document_classifications {
        int id PK
        int document_id UK,FK
        varchar document_type
        varchar predicted_document_type
        float confidence_score
        json matched_keywords
        text classification_reason
        bool needs_review
        bool is_manually_reviewed
        datetime reviewed_at
        float processing_time_ms
        datetime created_at
        datetime updated_at
    }

    document_workflows {
        int id PK
        int document_id UK,FK
        int user_id FK
        varchar workflow_status
        varchar assigned_queue
        text routing_reason
        text rejection_reason
        bool is_manually_reviewed
        int reviewed_by FK
        datetime reviewed_at
        json workflow_metadata
        datetime created_at
        datetime updated_at
        datetime completed_at
    }

    workflow_history {
        int id PK
        int workflow_id FK
        int document_id FK
        int user_id FK
        varchar action
        varchar previous_status
        varchar new_status
        varchar previous_queue
        varchar new_queue
        text reason
        json event_metadata
        datetime created_at
    }

    processing_jobs {
        int id PK
        int document_id FK
        int user_id FK
        varchar status
        varchar active_lock_key UK
        varchar current_stage
        json completed_stages
        int progress_percentage
        varchar requested_extraction_mode
        varchar executed_extraction_mode
        json processing_options
        int attempt_count
        int max_attempts
        varchar error_code
        varchar error_message
        varchar worker_id
        datetime heartbeat_at
        datetime lease_expires_at
        datetime next_retry_at
        bool cancellation_requested
        datetime created_at
        datetime started_at
        datetime updated_at
        datetime completed_at
    }

    processing_job_stages {
        int id PK
        int job_id FK
        int document_id FK
        int attempt_number
        varchar stage_name
        varchar status
        text message
        float duration_ms
        json stage_metadata
        datetime started_at
        datetime completed_at
        datetime created_at
    }

    document_search_indexes {
        int id PK
        int document_id UK,FK
        int user_id FK
        text metadata_text
        text fields_text
        mediumtext sanitized_text
        varchar source_signature
        datetime updated_at
    }

    storage_cleanup_tasks {
        int id PK
        int document_id_ref
        int user_id_ref
        varchar stored_filename
        varchar file_path
        varchar status
        int attempt_count
        varchar last_error
        datetime created_at
        datetime resolved_at
    }

    export_history {
        int id PK
        int user_id FK
        varchar export_format
        varchar export_scope
        varchar status
        int requested_documents
        int exported_documents
        int exported_records
        varchar download_filename
        varchar failure_reason
        json options_summary
        datetime created_at
        datetime completed_at
    }
```

> **Note:** `storage_cleanup_tasks` stores non-FK logical references (`document_id_ref`, `user_id_ref`) so failed physical file unlinks remain retryable by `WorkerRunner` even after parent `documents` and `users` rows cascade-delete.
