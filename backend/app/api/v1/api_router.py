"""
V1 API Router Aggregator.
Combines all v1 endpoint modules into a single modular router.
"""
from fastapi import APIRouter
from app.api.v1.endpoints import health, auth, documents, workflows, analytics, jobs, data_exports

api_router = APIRouter()

# Register endpoint routers
api_router.include_router(health.router, prefix="/system", tags=["System Diagnostics"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(documents.router, prefix="/documents", tags=["Documents"])
api_router.include_router(workflows.document_workflow_router, prefix="/documents", tags=["Workflows"])
api_router.include_router(workflows.workflows_router, prefix="/workflows", tags=["Workflows"])
api_router.include_router(jobs.document_jobs_router, prefix="/documents", tags=["Processing Jobs"])
api_router.include_router(jobs.jobs_router, prefix="/jobs", tags=["Processing Jobs"])
api_router.include_router(analytics.analytics_router, prefix="/analytics", tags=["Analytics"])
api_router.include_router(analytics.reports_router, prefix="/reports", tags=["Reports"])
api_router.include_router(data_exports.router, prefix="/exports", tags=["Structured Data Exports"])
