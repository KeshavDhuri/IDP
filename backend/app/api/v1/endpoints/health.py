"""
System Health and Diagnostics Endpoints.
Provides service status, configuration verification, and system readiness metrics.
"""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import text
from app.core.config import Settings, get_settings
from app.database.session import engine
from app.processors.ai import classify_provider_locality, get_ai_provider

router = APIRouter()


def check_database_connectivity() -> bool:
    """Performs a lightweight ping to verify MySQL connectivity."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@router.get("/health", summary="Basic Health Check", tags=["System Diagnostics"])
async def health_check(settings: Settings = Depends(get_settings)):
    """
    Lightweight health check for container orchestration and uptime monitoring.
    """
    db_connected = check_database_connectivity()
    return {
        "status": "healthy" if db_connected else "degraded",
        "service": settings.APP_NAME,
        "version": settings.VERSION,
        "environment": settings.APP_ENV,
        "database": "MySQL",
        "database_connected": db_connected,
        "database_target": "MySQL",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/status", summary="Detailed System Status", tags=["System Diagnostics"])
async def system_status(settings: Settings = Depends(get_settings)):
    """
    Detailed system configuration and environment status.
    Safe for diagnostics (does not expose credentials or passwords).
    """
    # Check directory access
    storage_ok = settings.ABSOLUTE_STORAGE_DIR.exists()
    temp_ok = settings.ABSOLUTE_TEMP_DIR.exists()
    db_connected = check_database_connectivity()

    # Safe non-secret AI capability status
    provider = get_ai_provider(settings, strict=False)
    locality = classify_provider_locality(provider)
    policy_permitted = (locality == "local") or bool(settings.AI_ALLOW_EXTERNAL_PROVIDERS)
    ai_ready = bool(settings.AI_EXTRACTION_ENABLED and provider.is_available() and policy_permitted)

    return {
        "status": "operational" if db_connected else "degraded",
        "application": {
            "name": settings.APP_NAME,
            "version": settings.VERSION,
            "environment": settings.APP_ENV,
            "debug": settings.DEBUG,
        },
        "database": {
            "engine": "MySQL",
            "host": settings.MYSQL_HOST,
            "port": settings.MYSQL_PORT,
            "database_name": settings.MYSQL_DATABASE,
            "user": settings.MYSQL_USER,
            "connected": db_connected,
        },
        "storage": {
            "storage_directory": str(settings.ABSOLUTE_STORAGE_DIR),
            "storage_ready": storage_ok,
            "temp_directory": str(settings.ABSOLUTE_TEMP_DIR),
            "temp_ready": temp_ok,
            "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
        },
        "processing": {
            "ocr_engine": settings.OCR_ENGINE,
            "confidence_threshold": settings.DEFAULT_CONFIDENCE_THRESHOLD,
            "worker_concurrency": settings.WORKER_CONCURRENCY,
            "job_max_attempts": settings.JOB_MAX_ATTEMPTS,
            "job_lease_timeout_seconds": settings.JOB_LEASE_TIMEOUT_SECONDS,
        },
        "ai": {
            "enabled": bool(settings.AI_EXTRACTION_ENABLED),
            "provider": provider.provider_name,
            "provider_available": ai_ready,
            "locality": locality,
            "external_providers_allowed": bool(settings.AI_ALLOW_EXTERNAL_PROVIDERS),
            "default_mode": settings.AI_DEFAULT_MODE if ai_ready else "rule_based",
        },
        "cors": {
            "allowed_origins": settings.CORS_ORIGINS,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
