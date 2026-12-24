from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.ai_assistant import TicketAssistRequest, TicketAssistResponse
from app.services.ai_assistant_service import assist_ticket
from app.schemas.ticket import TicketRead
from app.schemas.ticket_guidance import Adoption, GuidanceRequest
from app.services import ticket_guidance, ticket_service

TicketId = Annotated[int, Path(gt=0, le=9007199254740991)]
Staff = Annotated[User, Depends(require_roles("ADMIN", "AGENT"))]

router = APIRouter(prefix="/ai", tags=["AI Assistant"])
DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post("/assist/ticket", response_model=TicketAssistResponse, summary="分析工单并推荐分类和优先级")
def assist_ticket_endpoint(data: TicketAssistRequest, db: DB, current_user: CurrentUser):
    try:
        result = assist_ticket(
            db,
            data,
            actor_user_id=current_user.id,
            actor_username=current_user.username,
            actor_role=current_user.role.code,
        )
        db.commit()
        return result
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="无法确认分析记录已保存。请先检查 AI 管理中的调用记录及数据库迁移，避免重复调用。") from exc


@router.post("/assist/tickets/{ticket_id}", summary="分析可访问的工单并生成回复草稿")
def guidance(ticket_id: TicketId, data: GuidanceRequest, db: DB, actor: Staff):
    try:
        result = ticket_guidance.analyse(db, actor, ticket_id, data.remote)
        db.commit()
        return result
    except ticket_service.TicketNotFoundError as exc:
        raise HTTPException(404, "工单不存在或无权查看。") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "分析暂不可用，请核查数据库和用量记录。") from exc


@router.post("/assist/tickets/{ticket_id}/adopt", response_model=TicketRead, summary="确认采纳工单分类和优先级")
def adopt_guidance(ticket_id: TicketId, data: Adoption, db: DB, actor: Staff):
    try:
        return ticket_guidance.adopt(db, actor, ticket_id, data)
    except ticket_service.TicketNotFoundError as exc:
        raise HTTPException(404, "工单不存在或无权操作。") from exc
    except ticket_service.CategoryNotFoundError as exc:
        raise HTTPException(409, "分类已失效，请重新分析。") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "无法确认更新结果，请先检查工单历史。") from exc
