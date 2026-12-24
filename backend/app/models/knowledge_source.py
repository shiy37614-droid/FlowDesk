from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class KnowledgeSource(Base):
    __tablename__ = "knowledge_sources"
    __table_args__ = (
        Index("idx_knowledge_sources_submitted", "submitted_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"},
    )

    ticket_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("tickets.id", ondelete="RESTRICT"), primary_key=True, autoincrement=False,
    )
    article_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), ForeignKey("knowledge_articles.id", ondelete="RESTRICT"), unique=True,
    )
    submitted_by: Mapped[int] = mapped_column(BIGINT(unsigned=True), ForeignKey("users.id", ondelete="RESTRICT"))
    engine: Mapped[str] = mapped_column(String(16))
    draft_digest: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
