from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.category import Category
from app.models.knowledge_article import KnowledgeArticle
from app.models.knowledge_source import KnowledgeSource
from app.schemas.knowledge import ArticleWrite


def list_articles(db: Session, *, admin: bool, page: int, page_size: int,
                  keyword: str | None = None, category_id: int | None = None,
                  status: str | None = None, from_tickets: bool = False):
    conditions = []
    if not admin:
        conditions.append(KnowledgeArticle.status == "PUBLISHED")
    elif status:
        conditions.append(KnowledgeArticle.status == status)
    if from_tickets:
        conditions.append(select(KnowledgeSource.article_id).where(
            KnowledgeSource.article_id == KnowledgeArticle.id
        ).exists())
    if category_id is not None:
        conditions.append(KnowledgeArticle.category_id == category_id)
    if keyword and keyword.strip():
        query = keyword.strip()
        conditions.append(or_(
            KnowledgeArticle.title.contains(query, autoescape=True),
            KnowledgeArticle.summary.contains(query, autoescape=True),
            KnowledgeArticle.content.contains(query, autoescape=True),
        ))
    total = db.scalar(select(func.count(KnowledgeArticle.id)).where(*conditions)) or 0
    rows = db.scalars(
        select(KnowledgeArticle).options(selectinload(KnowledgeArticle.category))
        .where(*conditions)
        .order_by(KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    return rows, total


def find_article(db: Session, article_id: int, *, admin: bool, lock: bool = False):
    statement = select(KnowledgeArticle).where(KnowledgeArticle.id == article_id)
    if not admin:
        statement = statement.where(KnowledgeArticle.status == "PUBLISHED")
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def save_article(db: Session, *, data: ArticleWrite, actor_id: int,
                 article: KnowledgeArticle | None = None, commit: bool = True):
    category = db.get(Category, data.category_id)
    if category is None:
        raise ValueError("工单分类不存在")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    if article is None:
        article = KnowledgeArticle(created_by=actor_id, created_at=now)
        db.add(article)
    for key, value in data.model_dump().items():
        setattr(article, key, value)
    article.updated_by = actor_id
    article.updated_at = now
    article.category = category
    if commit:
        db.commit()
        db.refresh(article)
    else:
        db.flush()
    return article
