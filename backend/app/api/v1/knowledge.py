from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import KnowledgeSource, User
from app.schemas.knowledge import (
    ArticleList, ArticleRead, ArticleStatus, ArticleSummary, ArticleUpdate, ArticleWrite,
    CapturePreview, CaptureSource, CaptureStats, CaptureSubmit,
)
from app.services import knowledge_capture
from app.services.audit_log_service import record_audit_event
from app.services.knowledge_service import find_article, list_articles, save_article

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])
DB = Annotated[Session, Depends(get_db)]
Reader = Annotated[User, Depends(get_current_user)]
Admin = Annotated[User, Depends(require_roles("ADMIN"))]
Staff = Annotated[User, Depends(require_roles("ADMIN", "AGENT"))]
ArticleId = Annotated[int, Path(gt=0)]


def _db_error(db: Session):
    db.rollback()
    return HTTPException(503, "知识库暂时不可用")


@router.get("", response_model=ArticleList)
def list_endpoint(db: DB, current_user: Reader,
                  keyword: Annotated[str | None, Query(max_length=200)] = None,
                  category_id: Annotated[int | None, Query(gt=0)] = None,
                  status: ArticleStatus | None = None,
                  from_tickets: bool = False,
                  page: Annotated[int, Query(ge=1, le=100000)] = 1,
                  page_size: Annotated[int, Query(ge=1, le=50)] = 12):
    admin = current_user.role.code == "ADMIN"
    if not admin and (from_tickets or status not in (None, "PUBLISHED")):
        raise HTTPException(403, "没有权限查看未发布文章")
    try:
        rows, total = list_articles(db, admin=admin, page=page, page_size=page_size,
                                    keyword=keyword, category_id=category_id, status=status, from_tickets=from_tickets)
        return ArticleList(items=[ArticleSummary.from_article(row) for row in rows],
                           total=total, page=page, page_size=page_size,
                           total_pages=(total + page_size - 1) // page_size)
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc


@router.get("/capture/stats", response_model=CaptureStats)
def capture_stats(db: DB, _admin: Admin):
    try:
        return knowledge_capture.stats(db)
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc


@router.post("/tickets/{ticket_id}/preview")
def capture_preview(ticket_id: ArticleId, data: CapturePreview, db: DB, actor: Staff):
    try:
        return knowledge_capture.preview(db, actor, ticket_id, data)
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc


@router.post("/tickets/{ticket_id}/submit", response_model=CaptureSource, status_code=201)
def capture_submit(ticket_id: ArticleId, data: CaptureSubmit, db: DB, actor: Staff):
    try:
        return knowledge_capture.submit(db, actor, ticket_id, data)
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc


@router.get("/{article_id}", response_model=ArticleRead, response_model_exclude_none=True)
def detail_endpoint(article_id: ArticleId, db: DB, current_user: Reader):
    try:
        article = find_article(db, article_id, admin=current_user.role.code == "ADMIN")
        if article is None:
            raise HTTPException(404, "文章不存在或未公开")
        result = ArticleRead.from_article(article)
        if current_user.role.code == "ADMIN":
            source = db.scalar(select(KnowledgeSource).where(KnowledgeSource.article_id == article_id))
            if source:
                result.source = CaptureSource.model_validate(source)
        return result
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc


@router.post("", response_model=ArticleRead, response_model_exclude_none=True, status_code=201)
def create_endpoint(data: ArticleWrite, request: Request, db: DB, current_user: Admin):
    try:
        article = save_article(db, data=data, actor_id=current_user.id)
        result = ArticleRead.from_article(article)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc
    record_audit_event(db, action="knowledge.created", resource_type="knowledge_article",
                       resource_id=result.id, description="创建知识库文章",
                       actor=current_user, details={"status": result.status}, request=request)
    return result


@router.put("/{article_id}", response_model=ArticleRead, response_model_exclude_none=True)
def update_endpoint(article_id: ArticleId, data: ArticleUpdate, request: Request, db: DB, current_user: Admin):
    try:
        article = find_article(db, article_id, admin=True, lock=True)
        if article is None:
            raise HTTPException(404, "文章不存在")
        previous_status = article.status
        source = db.scalar(select(KnowledgeSource).where(KnowledgeSource.article_id == article_id).with_for_update())
        if source:
            knowledge_capture.review(db, current_user, article, source, data)
        elif data.revision is not None or data.reviewed:
            raise HTTPException(422, "此文章没有工单草稿审核记录")
        payload = ArticleWrite(**data.model_dump(include=set(ArticleWrite.model_fields)))
        article = save_article(db, data=payload, actor_id=current_user.id, article=article)
        result = ArticleRead.from_article(article)
        if source:
            result.source = CaptureSource.model_validate(source)
            return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except SQLAlchemyError as exc:
        raise _db_error(db) from exc
    record_audit_event(db, action="knowledge.updated", resource_type="knowledge_article",
                       resource_id=result.id, description="更新知识库文章",
                       actor=current_user, details={"previous_status": previous_status, "status": result.status},
                       request=request)
    return result
