# Hybrid AI Decision & Fallback Flow

Decision matrix in `HybridExtractionOrchestrator` (`backend/app/processors/extraction/hybrid_orchestrator.py`), privacy/SSRF enforcement (`privacy.py`), and `EvidenceVerifier` grounding checks.

```mermaid
flowchart TD
    Start["normalize_mode(requested_mode, AI_EXTRACTION_ENABLED)"] --> ModeSplit{"Execution Mode"}

    ModeSplit -- "rule_based" --> DetOnly["Deterministic Category Extractor + Validators"]
    DetOnly --> EndRule["Return Rule-Based Results (0 AI calls)"]

    ModeSplit -- "ai" --> AIPrivacy["Enforce Endpoint SSRF, Loopback/Trusted Host,<br/>External Opt-In & PII Redaction Policies"]
    AIPrivacy --> AICall["Bound Text (AI_MAX_INPUT_CHARS=9000, 70% head / 30% tail)<br/>Call OpenAI-Compatible / Ollama Provider"]
    AICall -- "Success" --> AIVerify["EvidenceVerifier + Instruction-Taint Filter<br/>(ungrounded/tainted -> needs_review=True, conf<=0.15)"]
    AICall -- "Provider Error" --> AIFail["Fail Job (AI_DISABLED / AI_PROVIDER_UNAVAILABLE / retry)"]

    ModeSplit -- "hybrid" --> HybridDet["Pass 1: Deterministic Category Extractors + SharedDomainValidator"]
    HybridDet --> GapCheck{"_analyze_deterministic_gaps():<br/>1. Missing core scalar fields<br/>2. Unvalidated or conf < 0.70<br/>3. Incomplete / missed layout table<br/>4. Academic year or score cue gap<br/>5. <2 fields with rich layout / >=80 chars"}

    GapCheck -- "No Triggers" --> SkipAI["Skip AI (mode_executed=hybrid, ai_invoked=false)"]
    GapCheck -- "Triggers Found" --> Guard{"AI Enabled, Provider Ready,<br/>& SSRF/Privacy Checks Pass?"}

    Guard -- "No (Disabled / Unavailable / Blocked)" --> Fallback["mode_executed=hybrid_fallback_rule_based<br/>Emit warning; preserve deterministic fields"]
    Guard -- "Yes" --> HybridAICall["Pass 2: Call Provider with Compact Schema & Prompt Framing"]

    HybridAICall -- "Retryable/Provider Error" --> Fallback
    HybridAICall -- "JSON Response" --> Grounding["EvidenceVerifier Grounding & Prompt-Injection Check"]
    Grounding --> DropTaint["Drop ungrounded / instruction-tainted AI candidates;<br/>mask & flag AI sensitive identifiers (conf<=0.68)"]
    DropTaint --> Reconcile["EvidenceVerifier.reconcile_pair()<br/>Agree -> hybrid_verified | Conflict -> hybrid_conflict + needs_review"]
    Reconcile --> Out["Persist Merged Fields + Warnings (mode_executed=hybrid)"]
```
