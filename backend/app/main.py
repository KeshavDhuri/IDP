"""
Intelligent Document Processing (IDP) Backend Application.
Production-grade FastAPI application initialization and configuration.
"""
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import Settings, get_settings
from app.core.logging import setup_logging, get_logger
from app.core.middleware import (
    request_tracing_and_timing_middleware,
    register_exception_handlers,
)
from app.api.v1.api_router import api_router
from app.api.v1.endpoints.health import health_check, system_status

# Initialize configuration
settings = get_settings()

# Initialize structured logging
logger = setup_logging(debug=settings.DEBUG)


def create_application() -> FastAPI:
    """
    Application factory that initializes and configures the FastAPI application.
    """
    app = FastAPI(
        title=settings.APP_NAME,
        description=(
            "Production-grade AI-powered Document Processing System (MySQL Edition). "
            "Automates ingestion, OCR, classification, structured extraction, "
            "and human-in-the-loop review for Invoices, Resumes, and Receipts."
        ),
        version=settings.VERSION,
        docs_url="/docs" if settings.DEBUG else None,
        redoc_url="/redoc" if settings.DEBUG else None,
        openapi_url="/openapi.json" if settings.DEBUG else None,
    )

    # 1. Register Request Tracing & Timing Middleware
    app.add_middleware(BaseHTTPMiddleware, dispatch=request_tracing_and_timing_middleware)

    # 2. Register CORS Middleware with settings-driven origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Origin",
            "X-Requested-With",
            "X-Request-ID",
        ],
        expose_headers=[
            "X-Request-ID",
            "X-Process-Time-MS",
            "Content-Disposition",
            "Retry-After",
            "X-Export-Id",
            "X-Export-Document-Count",
            "X-Export-Record-Count",
            "X-Export-Omitted-Count",
            "X-Export-Warning-Count",
        ],
    )

    # 3. Register Global Exception Handlers
    register_exception_handlers(app)

    # 4. Include V1 API Router
    app.include_router(api_router, prefix=settings.API_V1_STR)

    # 5. Top-level convenience routes
    @app.get("/", tags=["System"])
    async def root():
        return {
            "message": "Welcome to the Intelligent Document Processing (IDP) API",
            "environment": settings.APP_ENV,
            "version": settings.VERSION,
            "docs_url": "/docs" if settings.DEBUG else "Disabled in production",
            "health_check": "/health",
            "status_check": "/status",
            "api_v1_prefix": settings.API_V1_STR,
        }

    # Top-level direct alias for health check
    app.add_api_route("/health", health_check, methods=["GET"], tags=["System Diagnostics"])
    app.add_api_route("/status", system_status, methods=["GET"], tags=["System Diagnostics"])

    logger.info("FastAPI Application initialized successfully in %s mode", settings.APP_ENV)
    return app


# Active FastAPI app instance for Uvicorn
app = create_application()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.APP_PORT,
        reload=settings.DEBUG,
    )
