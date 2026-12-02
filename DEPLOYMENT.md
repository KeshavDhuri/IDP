# IDP Platform — Deployment & Operations Guide

Portable runbook for operating the Intelligent Document Processing (IDP) platform in **Native Windows** mode or **Docker Compose** mode.

---

## 1. Architecture Overview

| Component | Role | Native Mode | Docker Mode |
|---|---|---|---|
| **Frontend UI** | React + Vite SPA | Vite dev/preview on `127.0.0.1:5173` | Nginx (`nginxinc/nginx-unprivileged:1.27-alpine`) on `127.0.0.1:5173 -> 8080`, proxying `/api/` to `api:8000` |
| **Backend API** | FastAPI REST service + JWT + RBAC/tenant isolation | Uvicorn on `127.0.0.1:8000` | `python:3.11-slim-bookworm` container on `127.0.0.1:8000 -> 8000` (internal network + loopback) |
| **Background Worker** | Durable DB-leased async pipeline (`app.worker`) | Standalone Python process (`--concurrency 2`) | Separate container sharing `idp_document_storage:/app/storage` |
| **Migrations** | Schema sync (`alembic upgrade head`, head `0008_phase16_exports`) | Verified on startup before API launch | One-time `migrate` service completes before `api` & `worker` start |
| **Database** | MySQL 8 | Host MySQL `127.0.0.1:3306` (`idp_db`) | Isolated `mysql:8.0.40` container (`idp_docker_mysql_data`, internal network only) |
| **OCR Engine** | Tesseract OCR (`eng` + `osd`) | Host `tesseract` binary | Bundled in `backend/Dockerfile` (`tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-osd`) |
| **Local AI (Optional)** | Host Ollama (`qwen2.5:3b`) | `http://localhost:11434/v1` via `.env.ollama` | `http://host.docker.internal:11434/v1` + `AI_TRUSTED_LOCAL_HOSTS=host.docker.internal` |

---

## 2. Host Prerequisites & Docker Installation (Windows)

### Native Mode Prerequisites
- **Python 3.11+** with `backend/.venv` initialized (`pip install -r backend/requirements.txt`)
- **Node.js 20+** with `frontend/node_modules` installed (`npm ci` / `npm install`)
- **MySQL 8.0** running on configured host/port (`127.0.0.1:3306`)
- **Tesseract OCR 5+** (`eng` & `osd` traineddata) on `PATH` or default install path
- **Optional AI (`-AI`)**: **Ollama** serving `qwen2.5:3b` on `127.0.0.1:11434`

### Docker Mode Prerequisites (When `docker` / WSL2 Are Unavailable)
1. Enable virtualization in UEFI/BIOS (already verified enabled when `HypervisorPresent=True`).
2. Install WSL2 from an **elevated Administrator PowerShell**:
   ```powershell
   wsl --install
   ```
   Reboot Windows if prompted.
3. Install **Docker Desktop for Windows** with the **WSL2 engine** enabled (adds `docker` and `docker compose` v2 CLI).
4. Start Docker Desktop and verify in a new terminal:
   ```powershell
   wsl --status
   docker compose version
   ```

---

## 3. Environment Configuration & Secret Setup

Never commit `.env`, `.env.ollama`, or `.env.docker` to Git (all are ignored by `.gitignore`).

### Generate Strong Secrets
```powershell
.\backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Native Configuration
- `.env` — base configuration (AI disabled by default: `AI_EXTRACTION_ENABLED=False`). Copy from `.env.example` and replace defaults before production use.
- `.env.ollama` *(optional)* — local Ollama preset (`AI_EXTRACTION_ENABLED=true`, `AI_PROVIDER=ollama`, `AI_BASE_URL=http://localhost:11434/v1`, `AI_MODEL=qwen2.5:3b`, `AI_DEFAULT_MODE=hybrid`).

### Docker Configuration
```powershell
Copy-Item .env.docker.example .env.docker
```
Edit `.env.docker` and set strong random values for:
- `SECRET_KEY` (required `>= 32` characters when `APP_ENV=production`)
- `MYSQL_PASSWORD` and `MYSQL_ROOT_PASSWORD`

To enable **Hybrid mode with host Ollama** in `.env.docker` (without exposing Ollama publicly):
```env
AI_EXTRACTION_ENABLED=True
AI_PROVIDER=ollama
AI_BASE_URL=http://host.docker.internal:11434/v1
AI_MODEL=qwen2.5:3b
AI_DEFAULT_MODE=hybrid
AI_TRUSTED_LOCAL_HOSTS=host.docker.internal
AI_ALLOW_EXTERNAL_PROVIDERS=False
```

---

## 4. One-Command Lifecycle (`start.ps1`, `stop.ps1`, `restart.ps1`, `status.ps1`)

All scripts derive paths dynamically from `$PSScriptRoot`, track owned PIDs in `.runtime/native_state.json`, check port conflicts before launch, and avoid terminating unrelated applications.

### Native Mode
```powershell
.\start.ps1                # Deterministic Rule-Based mode (AI disabled); opens browser after ready
.\start.ps1 -AI            # Hybrid mode using .env.ollama + host Ollama
.\start.ps1 -NoBrowser     # Headless start without launching browser tab
.\status.ps1 -Mode native  # Inspect tracked PIDs and /health telemetry
.\restart.ps1 -AI          # Graceful tracked stop + clean restart
.\stop.ps1                 # Stop tracked API, worker, and frontend processes cleanly
```

### Docker Mode
```powershell
.\start.ps1 -Mode docker -Build       # Build images, run MySQL + Alembic migrate + API + Worker + Nginx UI (Rule-Based)
.\start.ps1 -Mode docker -AI -Build   # Enable Hybrid AI via host.docker.internal:11434
.\status.ps1 -Mode docker             # Show container health & status
.\restart.ps1 -Mode docker            # Stop containers cleanly & recreate
.\stop.ps1 -Mode docker               # Stop containers (preserves persistent DB and document storage volumes)
```

---

## 5. Health Checks, Logs & Resource Sizing

- **Liveness / Readiness Endpoints:**
  - `GET /health` -> HTTP `200` with `database_connected`, `ocr_available`, `ai_enabled`.
  - `GET /status` -> Detailed non-secret DB, storage, OCR, worker, and AI configuration telemetry.
  - Same-origin in Docker via Nginx: `http://127.0.0.1:5173/api/v1/system/health` & `/api/v1/system/status`.
- **Worker Availability:**
  - Native: monitored via tracked PID in `.runtime/native_state.json` and active polling against MySQL jobs table.
  - Docker: `worker` service runs a dedicated Python DB + Tesseract `HEALTHCHECK` (`30s` interval) and `stop_grace_period: 30s`.
- **Bounded Logs:**
  - Native: logs written to `.runtime/logs/*.log` with `5 MB` pre-start rotation (`.prev`).
  - Docker: Compose `json-file` driver capped at `10m` x `3` files per service.
- **Measured Resource Footprint:**
  - **Native Mode (Idle / Active Smoke):** API (`uvicorn`) ~`125 MB` RAM (`+4 MB` stub), Worker ~`112 MB` RAM (`+4 MB` stub), Vite (`node`) ~`114 MB` RAM.
  - **Docker Mode (`docker stats`, Rule-Based Healthy Stack):** `frontend` (`16.6 MiB`), `worker` (`96.1 MiB`), `api` (`107.2 MiB`), `mysql` (`416.4 MiB`) — **~`636 MiB` total**.
  - Recommended Host Minimum (Rule-Based Docker + MySQL): `4 GB` RAM, `2` vCPUs, `10 GB` free disk (images + volumes).
  - Recommended With Local `qwen2.5:3b` Ollama: `16 GB` system RAM (`8 GB` VRAM recommended) + `~5 GB` model storage.

---

## 6. Persistence, Backup & Restore

Docker uses isolated named volumes (`idp_docker_mysql_data` and `idp_docker_document_storage`) and **never** touches host MySQL or `backend/storage/uploads`.

### Backup (Docker)
```powershell
# 1. Backup MySQL schema + data (isolated container DB)
docker compose --env-file .env.docker exec -T mysql mysqldump --single-transaction --no-tablespaces -u"$env:MYSQL_USER" -p"$env:MYSQL_PASSWORD" "$env:MYSQL_DATABASE" > backup_idp_db.sql

# 2. Backup shared document storage volume
docker run --rm -v idp_docker_document_storage:/data -v "${PWD}:/backup" alpine:3.20 tar czf /backup/backup_storage.tar.gz -C /data .
```

### Restore (Docker — Non-Destructive Test Target Recommended First)
```powershell
docker compose --env-file .env.docker exec -T mysql mysql -u"$env:MYSQL_USER" -p"$env:MYSQL_PASSWORD" "$env:MYSQL_DATABASE" < backup_idp_db.sql
docker run --rm -v idp_docker_document_storage:/data -v "${PWD}:/backup" alpine:3.20 tar xzf /backup/backup_storage.tar.gz -C /data
```

### Native Backup
Use host `mysqldump` on `idp_db` and archive `backend/storage/uploads/`.

### Upgrade & Rollback
1. Back up database and storage before upgrading.
2. Pull new code -> run `.\start.ps1 -Mode docker -Build` (`migrate` runs `alembic upgrade head` automatically).
3. To roll back code, check out prior tag/commit, run `alembic downgrade <rev>` *only if* a schema rollback is safe for data, and rebuild/start containers.

---

## 7. Security Posture & Residual Risk Disclosure

### Enforced Controls
- **Production Guardrails (`APP_ENV=production`):** Rejects default or `<32`-char `SECRET_KEY`, enforces `DEBUG=False`, forbids wildcard `CORS_ORIGINS="*"`, disables `/docs` and `/openapi.json`, enforces strict JWT `type="access_token"`, and injects HTTP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`).
- **Network Isolation:** Compose publishes no MySQL port to host and binds `api`/`frontend` strictly to `127.0.0.1`. Host Ollama access uses explicit `AI_TRUSTED_LOCAL_HOSTS=host.docker.internal` while retaining link-local metadata (`169.254.0.0/16`) and arbitrary private-IP SSRF blocks.
- **Upload & Export Hygiene:** 25 MB upload caps (`client_max_body_size 30m` in Nginx), magic-byte validation, page/pixel limits, sensitive identifier masking, and CSV/XLSX formula-injection escaping (`=`, `+`, `-`, `@`).
- **Prompt-Injection / Evidence Hardening (Phase 19.2):** `EvidenceVerifier` and `AIExtractionEngine` reject matches whose evidence exists only on instruction-tainted lines (`SYSTEM OVERRIDE`, `Ignore all instructions`, `override field=`, `output field=`). Instruction-derived AI candidates stay `is_validated=False`, `needs_review=True`, confidence capped at `0.15`, and are dropped in `hybrid` mode.

### Residual Risks & Public Deployment Requirements
1. **TLS / HTTPS Termination:** Neither uvicorn nor the container Nginx HTTP listener terminates TLS. Any non-loopback or public deployment **must** sit behind a TLS-terminating reverse proxy (e.g., Caddy, Traefik, cloud ALB) enforcing HTTPS/HSTS and updating `CORS_ORIGINS` strictly to trusted HTTPS origins.
2. **Distributed Rate Limiting:** Built-in rate limiting (`RATE_LIMIT_*`) is **process-local in-memory**. Multi-replica or internet-facing deployments should add edge/API-gateway or Redis-backed rate limiting.
3. **LLM Prompt Injection Residual Risk:** No statistical language model is 100% immune to novel adversarial phrasing inside untrusted documents. Untainted evidence verification prevents instruction-derived values from being auto-validated (`is_validated=False`, `needs_review=True`), and `hybrid` (deterministic + grounded AI verification) or `rule_based` modes are strongly recommended over standalone `ai` mode in untrusted multi-tenant environments.
4. **Dependency Hygiene Status:** Frontend `react-router` / `react-router-dom` was updated to `7.18.7` (`npm audit --omit=dev`: `0` vulnerabilities) and `pip-audit` against `backend/requirements.txt` reports `0` known CVEs; continue running periodic `npm audit` and `pip-audit` checks before public releases.
