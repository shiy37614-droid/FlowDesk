from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.audit_log import AuditLogListResponse, AuditLogRead
from app.services.audit_log_service import export_audit_logs, query_audit_logs

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


def _csv_safe(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "\'" + value
    return value


def _filters(
    actor_user_id: int | None,
    action: str | None,
    resource_type: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
    keyword: str | None,
) -> dict:
    if start_at and end_at and start_at > end_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_at must be earlier than or equal to end_at",
        )
    return {
        "actor_user_id": actor_user_id,
        "action": action,
        "resource_type": resource_type,
        "start_at": start_at,
        "end_at": end_at,
        "keyword": keyword.strip() if keyword else None,
    }


@router.get(
    "/export",
    summary="管理员导出审计日志 CSV",
    response_class=Response,
)
def export_audit_logs_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    actor_user_id: Annotated[int | None, Query(gt=0)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    resource_type: Annotated[str | None, Query(max_length=32)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    keyword: Annotated[str | None, Query(max_length=100)] = None,
) -> Response:
    filters = _filters(actor_user_id, action, resource_type, start_at, end_at, keyword)
    try:
        rows = export_audit_logs(db, **filters)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audit log export failed",
        ) from exc

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow([
        "created_at_utc", "actor_username", "actor_role", "action",
        "resource_type", "resource_id", "description", "ip_address",
        "user_agent", "details_json",
    ])
    for row in rows:
        writer.writerow([
            row.created_at.isoformat() if row.created_at else "",
            _csv_safe(row.actor_username or ""),
            _csv_safe(row.actor_role or ""),
            _csv_safe(row.action),
            _csv_safe(row.resource_type),
            _csv_safe(row.resource_id or ""),
            _csv_safe(row.description),
            _csv_safe(row.ip_address or ""),
            _csv_safe(row.user_agent or ""),
            json.dumps(row.details, ensure_ascii=False, default=str) if row.details is not None else "",
        ])
    content = "\ufeff" + buffer.getvalue()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="flowdesk_audit_logs.csv"'},
    )


@router.get(
    "",
    response_model=AuditLogListResponse,
    summary="管理员分页查询审计日志",
)
def list_audit_logs_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    actor_user_id: Annotated[int | None, Query(gt=0)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    resource_type: Annotated[str | None, Query(max_length=32)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    keyword: Annotated[str | None, Query(max_length=100)] = None,
) -> AuditLogListResponse:
    filters = _filters(actor_user_id, action, resource_type, start_at, end_at, keyword)
    try:
        items, total = query_audit_logs(
            db,
            page=page,
            page_size=page_size,
            **filters,
        )
        return AuditLogListResponse(
            items=[AuditLogRead.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audit log query failed; verify the audit log SQL migration",
        ) from exc
