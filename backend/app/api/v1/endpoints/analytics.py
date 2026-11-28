"""
Analytics & Reporting Endpoints.
Provides tenant-isolated operational metrics, processing performance insights,
classification/workflow/review analytics, and downloadable CSV/PDF reports.
"""
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models.user import User
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    ClassificationAnalyticsResponse,
    DocumentAnalyticsResponse,
    HumanReviewAnalyticsResponse,
    ProcessingAnalyticsResponse,
    TrendsAnalyticsResponse,
    WorkflowAnalyticsResponse,
)
from app.services.analytics_service import (
    DateRangeFilter,
    analytics_service,
    parse_date_range,
)
from app.services.report_service import report_service

analytics_router = APIRouter()
reports_router = APIRouter()


def get_validated_date_filter(
    range: Optional[str] = Query(
        "all",
        description="Date preset: today, 7d, 30d, 90d, custom, or all",
    ),
    start_date: Optional[str] = Query(
        None,
        description="Inclusive start date (YYYY-MM-DD or ISO-8601) for custom range",
    ),
    end_date: Optional[str] = Query(
        None,
        description="Inclusive end date (YYYY-MM-DD or ISO-8601) for custom range",
    ),
) -> DateRangeFilter:
    """FastAPI dependency validating and normalizing date range query parameters."""
    return parse_date_range(range_preset=range, start_date=start_date, end_date=end_date)


@analytics_router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Analytics Overview",
    description="Returns combined tenant-isolated document, processing, classification, workflow, and review analytics.",
)
def get_analytics_overview(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewResponse:
    return analytics_service.get_overview(db=db, user_id=current_user.id, date_filter=date_filter)


@analytics_router.get(
    "/documents",
    response_model=DocumentAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Document Analytics",
)
def get_document_analytics(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentAnalyticsResponse:
    return analytics_service.get_document_analytics(db=db, user_id=current_user.id, date_filter=date_filter)


@analytics_router.get(
    "/processing",
    response_model=ProcessingAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Processing Performance Analytics",
)
def get_processing_analytics(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingAnalyticsResponse:
    return analytics_service.get_processing_analytics(db=db, user_id=current_user.id, date_filter=date_filter)


@analytics_router.get(
    "/classification",
    response_model=ClassificationAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Classification Analytics",
)
def get_classification_analytics(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClassificationAnalyticsResponse:
    return analytics_service.get_classification_analytics(db=db, user_id=current_user.id, date_filter=date_filter)


@analytics_router.get(
    "/workflows",
    response_model=WorkflowAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Workflow Analytics",
)
def get_workflow_analytics(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowAnalyticsResponse:
    return analytics_service.get_workflow_analytics(db=db, user_id=current_user.id, date_filter=date_filter)


@analytics_router.get(
    "/reviews",
    response_model=HumanReviewAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Human Review Analytics",
)
def get_review_analytics(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HumanReviewAnalyticsResponse:
    return analytics_service.get_human_review_analytics(db=db, user_id=current_user.id, date_filter=date_filter)


@analytics_router.get(
    "/trends",
    response_model=TrendsAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Operational Time-Series Trends",
)
def get_analytics_trends(
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrendsAnalyticsResponse:
    return analytics_service.get_trends(db=db, user_id=current_user.id, date_filter=date_filter)


@reports_router.get(
    "/export",
    status_code=status.HTTP_200_OK,
    summary="Export Downloadable Report (CSV or PDF)",
    dependencies=[Depends(rate_limit(scope="reports_export", setting_attr="RATE_LIMIT_EXPORT_PER_MINUTE"))],
    description=(
        "Exports tenant-isolated operational reports in CSV or PDF format across "
        "inventory, processing, classification, workflows, or reviews."
    ),
)
def export_report(
    format: str = Query("csv", description="Export format: csv or pdf"),
    report_type: str = Query(
        "inventory",
        description="Report dataset: inventory, processing, classification, workflows, or reviews",
    ),
    date_filter: DateRangeFilter = Depends(get_validated_date_filter),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    fmt, rtype = report_service.validate_report_params(format, report_type)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"idp_{rtype}_report_{timestamp}.{fmt}"

    if fmt == "csv":
        return StreamingResponse(
            report_service.stream_csv(
                db=db,
                user_id=current_user.id,
                report_type=rtype,
                date_filter=date_filter,
            ),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    pdf_bytes = report_service.generate_pdf_bytes(
        db=db,
        user_id=current_user.id,
        report_type=rtype,
        date_filter=date_filter,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

