from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Notification(Base):
    """A user-specific in-app notification."""

    __tablename__ = "notifications"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "event_key",
            name="uk_notifications_user_event",
        ),
        Index(
            "idx_notifications_user_read_created",
            "user_id",
            "is_read",
            "created_at",
        ),
        Index(
            "idx_notifications_ticket_created",
            "ticket_id",
            "created_at",
        ),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_0900_ai_ci",
            "comment": "站内通知表",
        },
    )

    id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True,
        comment="通知ID",
    )

    user_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey(
            "users.id",
            name="fk_notifications_user",
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        nullable=False,
        comment="接收用户ID",
    )

    ticket_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey(
            "tickets.id",
            name="fk_notifications_ticket",
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        nullable=True,
        comment="关联工单ID",
    )

    notification_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="通知类型",
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="通知标题",
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="通知内容",
    )

    event_key: Mapped[str] = mapped_column(
        String(191),
        nullable=False,
        comment="幂等事件键，避免重复通知",
    )

    link_url: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="前端跳转地址",
    )

    is_read: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
        comment="是否已读",
    )

    read_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
        comment="阅读时间",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="通知创建时间",
    )
