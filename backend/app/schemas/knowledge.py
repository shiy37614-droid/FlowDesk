from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ArticleStatus = Literal["DRAFT", "PUBLISHED", "ARCHIVED"]


class ArticleWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: int = Field(gt=0)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    # 12,000 Unicode characters fit within MySQL TEXT even with utf8mb4.
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]
    status: ArticleStatus = "DRAFT"


class ArticleSummary(BaseModel):
    id: int
    category_id: int
    category_name: str
    title: str
    summary: str
    status: ArticleStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_article(cls, article):
        return cls(
            id=article.id, category_id=article.category_id,
            category_name=article.category.name, title=article.title,
            summary=article.summary, status=article.status,
            created_at=article.created_at, updated_at=article.updated_at,
        )


class CaptureSource(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticket_id: int
    article_id: int
    revision: int
    engine: Literal["LOCAL_RULES", "REMOTE_AI", "LOCAL_FALLBACK"]


class ArticleRead(ArticleSummary):
    content: str
    source: CaptureSource | None = None

    @classmethod
    def from_article(cls, article):
        return cls(**ArticleSummary.from_article(article).model_dump(), content=article.content)


class ArticleList(BaseModel):
    items: list[ArticleSummary]
    total: int
    page: int
    page_size: int
    total_pages: int


class ArticleUpdate(ArticleWrite):
    revision: int | None = Field(default=None, gt=0, strict=True)
    reviewed: bool = Field(default=False, strict=True)


class CaptureInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaptureStamp(CaptureInput):
    engine: Literal["LOCAL_RULES", "REMOTE_AI", "LOCAL_FALLBACK"]
    expires: int = Field(gt=0, strict=True)
    signature: str = Field(pattern=r"^[a-f0-9]{64}$")


class CapturePreview(CaptureInput):
    remote: bool = Field(default=False, strict=True)
    stamp: CaptureStamp | None = None


class CaptureSubmit(CaptureInput):
    stamp: CaptureStamp
    article: ArticleWrite
    checked: bool = Field(strict=True)


class CaptureStats(BaseModel):
    generated: int
    submitted: int
    published: int
    pending: int
    adoption: float | None
