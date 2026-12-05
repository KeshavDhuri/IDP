# Human Review & Workflow State Machine

Automated queue routing rules (`backend/app/workflows/rules.py`), human review synchronization, transition constraints (`backend/app/workflows/base.py`), and post-reprocess snapshot checks (`processing_pipeline.py`).

```mermaid
stateDiagram-v2
    [*] --> processing: Auto-routed category\n(invoice, receipt, resume)
    [*] --> awaiting_review: Low confidence (< 0.70), unknown,\nunvalidated fields, or sensitive category\n(bank, identity, legal, academic)
    [*] --> failed: Extraction failed\n(queue: Processing Errors)
    [*] --> pending: Extraction record missing

    pending --> processing
    pending --> awaiting_review
    pending --> failed

    processing --> awaiting_review: Re-route or reprocess data changed
    processing --> approved: Reviewer approves workflow
    processing --> rejected: Reviewer rejects workflow
    processing --> completed: Mark completed
    processing --> failed

    awaiting_review --> approved: Approve Workflow OR auto-sync\nwhen 0 unvalidated fields remain
    awaiting_review --> rejected: Reject Workflow (+ rejection_reason)
    awaiting_review --> processing: Reassign queue / retry
    awaiting_review --> failed

    approved --> completed: Mark completed
    approved --> awaiting_review: Data snapshot changed after reprocess\n(review_required_after_reprocess=True)
    approved --> rejected

    rejected --> pending
    rejected --> awaiting_review

    completed --> [*]: Terminal status\n(reprocess delta logs warning in metadata)
```

## Review Preservation & Routing Priority Order

```mermaid
flowchart TD
    Eval["WorkflowEngine Evaluates Document"] --> P10{"Priority 10: doc.status == failed?"}
    P10 -- "Yes" --> QErr["Queue: Processing Errors | Status: failed"]
    P10 -- "No" --> P15{"Priority 15-30: missing extraction or classification?"}
    P15 -- "Yes" --> QMan1["Queue: Manual Review | Status: processing / pending / awaiting_review"]
    P15 -- "No" --> P40{"Priority 40-50: unknown or conf < 0.70 (not manually reviewed)?"}
    P40 -- "Yes" --> QMan2["Queue: Manual Review | Status: awaiting_review"]
    P40 -- "No" --> P60{"Priority 60: classification needs_review OR unvalidated fields > 0?"}
    P60 -- "Yes" --> QHum["Queue: Human Review | Status: awaiting_review"]
    P60 -- "No" --> P70["Priority 70-76: Route by Verified Document Category<br/>(Invoice Processing, Receipt Processing, Resume Processing,<br/>Financial Document Review, Identity Verification,<br/>Academic Verification, Legal Review)"]
```
