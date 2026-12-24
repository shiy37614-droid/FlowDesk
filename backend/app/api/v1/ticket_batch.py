from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.ticket_batch import BatchAssign, BatchPriority, BatchReceipt
from app.services.audit_log_service import request_metadata
from app.services.ticket_batch import change_batch

router = APIRouter(prefix="/batch")
Admin = Annotated[User, Depends(require_roles("ADMIN"))]
Database = Annotated[Session, Depends(get_db)]


def _submit(db, actor, data, request):
    try:
        return change_batch(db, actor, data, request_metadata(request))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "无法确认批量操作结果，请刷新列表并核对操作历史。") from exc


@router.patch("/assign", response_model=BatchReceipt, summary="批量首次分配工单")
def assign(data: BatchAssign, actor: Admin, db: Database, request: Request):
    return _submit(db, actor, data, request)


@router.patch("/priority", response_model=BatchReceipt, summary="批量调整工单优先级")
def priority(data: BatchPriority, actor: Admin, db: Database, request: Request):
    return _submit(db, actor, data, request)
