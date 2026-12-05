# System Architecture

High-level component architecture of the Intelligent Document Processing (IDP) platform covering presentation, API routing, durable background execution, OCR/AI extraction engines, and persistence.

```mermaid
flowchart TB
    User["Reviewer / Operator Browser"]

    subgraph WebTier["Frontend Tier"]
        SPA["React 18 + Vite 6 + Tailwind 3.4 SPA<br/>(Concept 4 Archival Workspace, Local Fira Fonts)"]
        Nginx["Reverse Proxy / Dev Server<br/>(Nginx 1.27 Alpine or Vite on 127.0.0.1:5173)"]
    end

    subgraph AppTier["Backend API & Worker Tier (FastAPI + Python 3.11)"]
        API["FastAPI API Server (uvicorn :8000)<br/>Middleware: Security Headers, Request ID, Rate Limiter"]
        Auth["Auth & Ownership Isolation<br/>(PyJWT HS256 + bcrypt rounds=12)"]
        Worker["WorkerRunner (app.worker)<br/>DB-Leased ThreadPoolExecutor (concurrency=2)"]
        Pipeline["UnifiedProcessingPipeline<br/>(6 Idempotent Fenced Stages)"]
    end

    subgraph Engines["Processing, Review & Export Engines"]
        PDF["PyMuPDF 1.25.1 Native Text & Page Renderer"]
        OCR["Tesseract OCR 5 (eng + osd) + Layout Extractor"]
        Classifier["Rule-Based 8-Category Classifier"]
        Hybrid["HybridExtractionOrchestrator<br/>(Deterministic + Selective AI + EvidenceVerifier)"]
        Workflow["WorkflowEngine & Audit Logger<br/>(Queue Rules + Reprocess Snapshot Guard)"]
        Exporter["Exporters (CSV Formula-Safe, JSON, Multi-Sheet XLSX, PDF)"]
    end

    subgraph DataTier["Persistence & Optional Local AI"]
        MySQL[("MySQL 8.0 (idp_db / idp_docker_db)<br/>13 Tables, Alembic Schema")]
        Disk[("Shared Local Storage<br/>/app/storage/uploads & temp")]
        Ollama["Optional Host Ollama LLM<br/>(qwen2.5:3b on localhost:11434 / host.docker.internal)"]
    end

    User --> Nginx
    Nginx --> SPA
    SPA -->|"/api/v1/* (Bearer JWT)"| API
    API --> Auth
    API --> MySQL
    API --> Disk
    API --> Exporter
    Worker -->|"FOR UPDATE SKIP LOCKED + Lease Heartbeat"| MySQL
    Worker --> Pipeline
    Pipeline --> PDF
    Pipeline --> OCR
    Pipeline --> Classifier
    Pipeline --> Hybrid
    Pipeline --> Workflow
    Pipeline --> Disk
    Hybrid -.->|"Trusted Local Opt-In + PII/SSRF Guard"| Ollama
```
