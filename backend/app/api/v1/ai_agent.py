import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.ai_agent import Approval, Change, Question
from app.schemas.ai_conversation import ChatQuestion
from app.services.ai_conversation import respond
from app.services import ai_agent_service as agent


router = APIRouter(prefix="/ai/agent", tags=["AI Agent"])
DB = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_roles("ADMIN"))]


@router.post("/search", summary="检索工单或已发布知识")
def search(data: Question, db: DB, admin: Admin):
    try:
        return agent.search(db, admin, data)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "检索服务暂不可用，请核对数据库和 AI 调用记录。") from exc


@router.get("/candidates/{ticket_id}", summary="按在办量和同类经验推荐处理人")
def candidates(ticket_id: Annotated[int, Path(gt=0, le=9007199254740991)], db: DB, admin: Admin):
    return agent.candidates(db, ticket_id)


@router.post("/preview", summary="生成五分钟有效的单张工单变更预览")
def preview(data: Change, db: DB, admin: Admin):
    return agent.proposal(db, admin, data, int(time.time()) + 300)


@router.post("/confirm", summary="确认并执行一项预览过的操作")
def confirm(data: Approval, db: DB, admin: Admin):
    try:
        return agent.execute(db, admin, data)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "无法确认执行结果，请先查看工单历史和操作审计。") from exc


@router.post("/chat", summary="管理员多轮问答与只读上下文恢复")
def chat(data: ChatQuestion, db: DB, admin: Admin):
    try:
        return respond(db, admin, data)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "问答服务暂不可用，请检查后端服务和用量记录。") from exc
