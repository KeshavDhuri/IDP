# Security Architecture, Audit Scope & Threat Model

Summary of implemented application security controls, verified audit scope, and prerequisites for internet-facing deployment.

---

## 1. Enforced Application Safeguards

| Control Domain | Implemented Safeguards (`backend/app/`) |
|---|---|
| **Authentication & Sessions** | `bcrypt` password hashing (`rounds=12`, `passlib` unused for runtime hashing). `PyJWT` (`HS256`/`HS384`/`HS512`) enforces `exp`, `sub`, active user status, and strict `"type": "access_token"`. In `APP_ENV=production`, startup refuses default or `<32`-char `SECRET_KEY`, requires `DEBUG=False`, disables `/docs`/`/openapi.json`, and rejects wildcard `CORS_ORIGINS="*"`. |
| **Tenant & Resource Isolation** | Every document, field, classification, job, workflow, search, analytics, and export query filters strictly by `user_id == current_user.id`, returning `404 Not Found` on cross-tenant access (`MAT-03`, Stage 18.3, Closure Audit). |
| **Upload & File Integrity** | `25 MB` max upload (`nginx.conf` `30m`), extension-to-MIME cross-checks (`PDF`, `PNG`, `JPEG`), 64 KB magic-byte signature inspection (`%PDF`, `\x89PNG\r\n\x1a\n`, `\xff\xd8\xff`), 0-byte rejection, UUID disk filenames, path-traversal/symlink checks (`resolve_safe_document_path`), `MAX_PDF_PAGES=100`, `MAX_OCR_PAGES=50`, `MAX_IMAGE_PIXELS=40_000_000`. |
| **PII Masking & External Redaction** | Sensitive identity/bank fields (`document_number`, `account_number`, etc.) mask leading characters preserving trailing digits (`is_sensitive=True`). Outbound AI calls default to `AI_ALLOW_EXTERNAL_PROVIDERS=False` and `AI_REDACT_PII_FOR_EXTERNAL=True` (`[REDACTED_ACCOUNT]`, `[REDACTED_ID]`, `[REDACTED_SSN]`, `[REDACTED_CARD]`). |
| **SSRF & Provider Guardrails** | `validate_ai_endpoint_url()` permits only `http`/`https`, resolves DNS IPs via `getaddrinfo()`, unconditionally blocks link-local metadata (`169.254.0.0/16`), unspecified (`0.0.0.0`), and multicast IPs, blocks private RFC-1918 targets unless allowlisted via `AI_TRUSTED_LOCAL_HOSTS`, disables HTTP redirects (`follow_redirects=False`), caps response payloads (`AI_MAX_RESPONSE_BYTES=1 MiB`), and scrubs API keys/Bearer tokens from logs. |
| **Prompt-Injection Defense** | System prompt isolates document contents under `untrusted_document_text`. `EvidenceVerifier` & `AIExtractionEngine` enforce schema keys and reject/taint candidates matching `INSTRUCTION_TAINT_PATTERNS`: dropped in `hybrid` mode; marked `is_validated=False`, `needs_review=True`, `confidence_score=0.15` with cleared evidence snippets in `ai` mode. |
| **Export & UI Injection Safety** | CSV and XLSX exporters neutralize spreadsheet formula prefixes (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed `'`), omit `raw_text`, storage paths, and API credentials, and emit `32,767`-char Excel cell truncation warnings. Frontend renders untrusted OCR/field strings as inert text (no `dangerouslySetInnerHTML`) and sanitizes `X-Request-ID` (`^[A-Za-z0-9._-]{1,64}$`). |
| **HTTP Headers & Container Hardening** | Sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Cache-Control: no-store` on `/api/*`. Docker runs `api`/`worker` as non-root `idpuser` (`uid 999`), `frontend` as `nginx-unprivileged` (`uid 101`), binds ports strictly to `127.0.0.1`, and keeps MySQL off host ports. |

---

## 2. Audit Scope Completed

- **Automated Backend Security Tests (`pytest`):** Covered auth tampering/expired/wrong-type JWT rejection, cross-tenant isolation, magic-byte spoofing, SSRF private/metadata IP blocking, `HO-EDGE-02` prompt-injection grounding quarantine, CSV formula injection, and rate-limit `429` enforcement (`274 passed`).
- **Dependency Hygiene Audits (`Phase 19`):** Ran `pip-audit -r backend/requirements.txt` (`0` known vulnerabilities after `PyJWT` migration replacing `python-jose`) and `npm audit --omit=dev` (`0` vulnerabilities after updating `react-router` / `react-router-dom` to `7.18.7`). *(Verified again during Phase 20 preparation.)*
- **Pre-Commit Secret & Repository Hygiene Scan:** Confirmed `.env`, `.env.docker`, `.env.ollama`, `.runtime/`, `.playwright-mcp/`, `.agent/`, `.agents/`, `.impeccable/`, and uploaded fixtures are git-ignored with zero tracked credentials or local user data.

---

## 3. Residual Risks & Public Deployment Requirements

1. **Public TLS / HTTPS Termination:** Built-in `uvicorn` and container Nginx listeners terminate plain HTTP on `127.0.0.1`. Production internet-facing deployments **must** place a TLS-terminating reverse proxy/load balancer in front of Nginx/API, enable HSTS, and restrict `CORS_ORIGINS` strictly to trusted HTTPS origins.
2. **Process-Local In-Memory Rate Limiting:** `SlidingWindowRateLimiter` (`core/rate_limit.py`) operates per API worker process. Multi-replica deployments require distributed gateway or Redis-backed rate limiting.
3. **LLM Prompt Injection Residual Risk:** No prompt or pattern filter guarantees immunity to arbitrary novel phrasing in untrusted documents. Deployments ingesting adversarial user documents should run `hybrid` or `rule_based` extraction and keep human review enabled.
4. **Container Base OS Image Scanning Coverage:** Python and npm application dependencies were audited cleanly (`pip-audit` / `npm audit`), whereas full container base OS image layer scanning (e.g., Trivy / Docker Scout against `python:3.11-slim-bookworm`, `nginxinc/nginx-unprivileged:1.27-alpine`, `mysql:8.0.40`) was not executed in host automation and should be integrated into CI/CD before public hosting.
5. **Single-Volume Storage Boundary:** Local disk storage assumes trusted host filesystem isolation; multi-node scaling requires object storage (e.g., S3) with server-side encryption.
