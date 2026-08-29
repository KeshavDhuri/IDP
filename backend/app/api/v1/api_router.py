"""
V1 API Router Aggregator.
Combines all v1 endpoint modules into a single modular router.
"""
from fastapi import APIRouter
from app.api.v1.endpoints import health, auth, documents

api_router = APIRouter()

# Register endpoint routers
api_router.include_router(health.router, prefix="/system", tags=["System Diagnostics"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(documents.router, prefix="/documents", tags=["Documents"])
