# Background Job Lifecycle

Durable MySQL-backed async job state machine (`backend/app/services/job_service.py` & `backend/app/worker.py`) enforcing single active job per document (`active_lock_key`), lease timeouts, heartbeats, exponential backoff, and stale lease recovery.

```mermaid
stateDiagram-v2
    [*] --> queued: POST /documents/{id}/jobs\n(active_lock_key = "doc:{id}")

    queued --> running: Worker claims via\nFOR UPDATE SKIP LOCKED\n(set worker_id, lease_expires_at,\nattempt_count + 1)
    queued --> cancelling: POST /jobs/{id}/cancel\n(cancellation_requested = True)
    queued --> cancelled: Direct cancel before claim\n(active_lock_key = NULL)
    queued --> failed: Unexpected dispatch failure\n(active_lock_key = NULL)

    running --> succeeded: All 6 stages finished\n(progress=100, active_lock_key=NULL)
    running --> retry_scheduled: Retryable error and\nattempt_count < max_attempts\n(backoff = min(base * 2^(n-1), max))
    running --> cancelling: Cancel requested mid-run
    running --> cancelled: Cooperative stage cancel check\n(active_lock_key = NULL)
    running --> failed: Permanent error OR\nattempts >= max_attempts\n(active_lock_key = NULL)

    retry_scheduled --> running: Next worker claim after next_retry_at
    retry_scheduled --> queued: Re-queued before claim
    retry_scheduled --> cancelling: Cancel requested while waiting
    retry_scheduled --> cancelled: Cancelled (active_lock_key=NULL)
    retry_scheduled --> failed: Exceeded attempts on recovery

    cancelling --> cancelled: Stage check / stale recovery\n(active_lock_key = NULL)
    cancelling --> succeeded: Pipeline committed final stage before abort
    cancelling --> failed: Terminal failure during abort
    cancelling --> retry_scheduled: Transient error before abort

    failed --> queued: POST /jobs/{id}/retry\n(re-acquire active_lock_key,\nexpand max_attempts if exhausted)
    cancelled --> queued: POST /jobs/{id}/retry\n(re-acquire active_lock_key)

    succeeded --> [*]
```

## Stale Lease Recovery & Heartbeat Fencing

```mermaid
flowchart LR
    HB["Worker Heartbeat Thread (every 10s)"] -->|"Extend lease_expires_at (+120s)"| DB[("processing_jobs")]
    Sweeper["Worker Stale Lease Sweeper (every 5 poll cycles)"] -->|"Query running/cancelling with lease_expires_at < now"| Check{"cancellation_requested?"}
    Check -- "Yes" --> Cancel["Set cancelled + active_lock_key=NULL"]
    Check -- "No & attempt < max" --> Retry["Set retry_scheduled + backoff delay"]
    Check -- "No & attempts exhausted" --> Fail["Set failed (WORKER_LEASE_EXPIRED) + active_lock_key=NULL"]
    Fence["Pre-Commit Lease Fence (acquire_lease_fence)"] -->|"Verify worker_id & unexpired lease before commit"| Commit["Safe Domain Commit"]
```
