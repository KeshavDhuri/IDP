# Docker Deployment Topology

Container architecture defined in `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, and `scripts/idp_lifecycle.ps1`.

```mermaid
flowchart TB
    Browser["Operator Browser"]

    subgraph Host["Host Machine (127.0.0.1 Bindings Only)"]
        PortUI["127.0.0.1:5173 -> 8080"]
        PortAPI["127.0.0.1:8000 -> 8000"]
        Ollama["Optional Host Ollama Service<br/>(localhost:11434, qwen2.5:3b)"]
    end

    subgraph Compose["Docker Compose Internal Network (project_default)"]
        Frontend["frontend (nginxinc/nginx-unprivileged:1.27-alpine, uid 101)<br/>Static Dist + Local WOFF2 Fonts + /api/ Reverse Proxy"]
        API["api (python:3.11-slim-bookworm, uid 999)<br/>FastAPI + uvicorn :8000 + Security Headers"]
        Worker["worker (python:3.11-slim-bookworm, uid 999)<br/>app.worker --concurrency 2 + Tesseract 5 (eng/osd)"]
        Migrate["migrate (one-shot init container)<br/>alembic upgrade head (0008_phase16_exports)"]
        MySQL[("mysql (mysql:8.0.40)<br/>Internal network only (no host port published)")]
    end

    subgraph Volumes["Isolated Persistent Named Volumes"]
        VolDB[("idp_docker_mysql_data -> /var/lib/mysql")]
        VolFiles[("idp_document_storage -> /app/storage")]
    end

    Browser --> PortUI --> Frontend
    Browser -.->|"Direct API / Swagger (DEV)"| PortAPI --> API
    Frontend -->|"/api/* & /health"| API
    Migrate -->|"Completed before api/worker start"| MySQL
    API --> MySQL
    Worker --> MySQL
    API --> VolFiles
    Worker --> VolFiles
    MySQL --> VolDB
    API -.->|"host.docker.internal:11434 (AI_TRUSTED_LOCAL_HOSTS)"| Ollama
    Worker -.->|"host.docker.internal:11434 (AI_TRUSTED_LOCAL_HOSTS)"| Ollama
```
