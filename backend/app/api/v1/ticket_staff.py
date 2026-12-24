from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.ticket import TicketRead
from app.schemas.ticket_staff import NoteCreate, NotePage, PriorityChange
from app.services.audit_log_service import request_metadata
from app.services.ticket_staff import list_notes, record_staff_action

router = APIRouter()
TicketID = Annotated[int, Path(gt=0, le=18446744073709551615)]
Staff = Annotated[User, Depends(require_roles("ADMIN", "AGENT"))]
Database = Annotated[Session, Depends(get_db)]


@router.get("/{ticket_id}/staff-notes", response_model=NotePage, summary="查看内部备注")
def notes(ticket_id: TicketID, actor: Staff, db: Database, response: Response,
          before: Annotated[int | None, Query(gt=0, le=18446744073709551615)] = None):
    response.headers["Cache-Control"] = "no-store"
    try:
        return list_notes(db, ticket_id, actor, before)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "内部备注暂不可用，请检查数据库迁移。") from exc


def _write(db, ticket_id, actor, data, request):
    try:
        return record_staff_action(db, ticket_id, actor, data, request_metadata(request))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "无法确认写入结果，请刷新后核对内部记录。") from exc


@router.post("/{ticket_id}/staff-notes", status_code=201, response_model=TicketRead, summary="添加内部备注")
def add_note(ticket_id: TicketID, actor: Staff, db: Database, data: NoteCreate, request: Request):
    return _write(db, ticket_id, actor, data, request)


@router.patch("/{ticket_id}/priority", response_model=TicketRead, summary="管理员调整优先级")
def change_priority(ticket_id: TicketID, actor: Annotated[User, Depends(require_roles("ADMIN"))],
                    db: Database, data: PriorityChange, request: Request):
    return _write(db, ticket_id, actor, data, request)
