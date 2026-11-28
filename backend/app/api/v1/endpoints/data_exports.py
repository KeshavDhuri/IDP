"""
Structured Data Export & Integration API Endpoints (Phase 16).

Provides authenticated document-level CSV, JSON, and Excel (.xlsx) exports across
single, selected, filtered (Phase 15), and category scopes, alongside export capability
discovery and metadata-only export history.
Preserves Phase 11 `/api/v1/reports/export` completely unchanged.
"""
from __future__ import annotations

import logging
from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models.user import User
from app.schemas.data_export import (
    ExportCapabilitiesResponse,
    ExportHistoryItemResponse,
    ExportHistoryListResponse,
    ExportRequest,
)
from app.services.data_export_service import data_export_service

logger = logging.getLogger("idp.api.exports")
router = APIRouter()


def build_export_http_response(res_payload: dict) -> Response:
    """Formats either a streaming CSV response or binary JSON/XLSX download response."""
    headers = {
        "Content-Disposition": f'attachment; filename="{res_payload["filename"]}"',
        "X-Content-Type-Options": "nosniff",
        "X-Export-Id": str(res_payload["export_id"]),
        "X-Export-Document-Count": str(res_payload["exported_documents"]),
        "X-Export-Record-Count": str(res_payload["exported_records"]),
        "X-Export-Omitted-Count": str(res_payload["omitted_count"]),
        "X-Export-Warning-Count": str(res_payload["warnings_count"]),
        "Access-Control-Expose-Headers": (
            "Content-Disposition, X-Export-Id, X-Export-Document-Count, "
            "X-Export-Record-Count, X-Export-Omitted-Count, X-Export-Warning-Count"
        ),
    }
    if res_payload.get("stream_iter") is not None:
        return StreamingResponse(
            res_payload["stream_iter"],
            media_type=res_payload["media_type"],
            headers=headers,
        )
    return Response(
        content=res_payload["content_bytes"],
        media_type=res_payload["media_type"],
        headers=headers,
    )


@router.get(
    "/capabilities",
    response_model=ExportCapabilitiesResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Structured Export Capabilities",
    description="Returns supported formats, scopes, limits, and category extraction field schemas.",
)
def get_export_capabilities(
    current_user: User = Depends(get_current_user),
) -> ExportCapabilitiesResponse:
    return ExportCapabilitiesResponse(**data_export_service.get_capabilities())


@router.get(
    "/history",
    response_model=ExportHistoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Structured Export History",
    description="Returns paginated metadata-only export history scoped to the authenticated user.",
)
def get_export_history(
    skip: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExportHistoryListResponse:
    rows, total = data_export_service.list_history(
        db=db,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
    )
    return ExportHistoryListResponse(
        total=total,
        skip=skip,
        limit=limit,
        history=[ExportHistoryItemResponse.model_validate(r) for r in rows],
    )


@router.post(
    "",
    status_code=status.HTTP_200_OK,
    summary="Create & Download Structured Data Export",
    dependencies=[Depends(rate_limit(scope="exports_download", setting_attr="RATE_LIMIT_EXPORT_PER_MINUTE"))],
    description=(
        "Exports structured extracted document data in CSV, JSON, or Excel (.xlsx) format "
        "for single, selected, Phase 15 filtered, or category-specific scopes with privacy masking, "
        "formula-injection protection, and review-quality controls."
    ),
)
def create_and_download_export(
    payload: ExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    result = data_export_service.execute_export(
        db=db,
        user_id=current_user.id,
        request=payload,
    )
    return build_export_http_response(result)
