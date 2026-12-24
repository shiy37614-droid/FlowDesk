from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.ticket_export import TicketExportRequest
from app.services.audit_log_service import record_audit_event
from app.services.ticket_export import ExportTooLarge, build_ticket_csv

router = APIRouter()


@router.post("/export", summary="导出全部筛选结果（管理员或处理人员）")
def export_tickets(
    data: TicketExportRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_roles("ADMIN", "AGENT"))],
) -> Response:
    if user.role.code != "ADMIN" and (data.assignee_id is not None or data.unassigned):
        raise HTTPException(403, "只有管理员可以按负责人筛选导出。")
    try:
        content, count = build_ticket_csv(db, user, data)
        filters = data.model_dump(mode="json", exclude={"fields", "keyword"}, exclude_none=True)
        audit = record_audit_event(
            db, actor=user, action="ticket.exported", resource_type="ticket",
            description="导出筛选工单 CSV",
            details={"row_count": count, "fields": data.fields, "filters": filters,
                     "keyword_used": bool(data.keyword and data.keyword.strip())},
            request=request,
        )
        if audit is None:
            raise HTTPException(503, "无法记录导出审计，未生成下载。请稍后重试。")
    except ExportTooLarge as exc:
        raise HTTPException(422, str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, "导出查询失败，请稍后重试。") from exc
    filename = f"flowdesk-tickets-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.csv"
    return Response(content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})
