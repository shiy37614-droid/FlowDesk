from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.ticket import Ticket
    from app.models.user import User


class TicketSatisfaction(Base):
    """Immutable customer rating captured once for a resolved ticket."""

    __tablename__ = "ticket_satisfactions"

    __table_args__ = (
        UniqueConstraint("ticket_id", name="uk_ticket_satisfactions_ticket"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="chk_ticket_satisfaction_rating"),
        Index("idx_ticket_satisfactions_agent_created", "agent_id", "created_at"),
        Index("idx_ticket_satisfactions_customer_created", "customer_id", "created_at"),
        Index("idx_ticket_satisfactions_created", "created_at"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_0900_ai_ci",
            "comment": "工单客户满意度评价（每张工单仅一次）",
        },
    )

    id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    ticket_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"),
        ForeignKey("tickets.id", name="fk_ticket_satisfactions_ticket", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"),
        ForeignKey("users.id", name="fk_ticket_satisfactions_customer", ondelete="RESTRICT"),
        nullable=False,
    )
    # Snapshot of the assigned Agent at the time the customer submits the rating.
    agent_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"),
        ForeignKey("users.id", name="fk_ticket_satisfactions_agent", ondelete="RESTRICT"),
        nullable=True,
    )
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    ticket: Mapped["Ticket"] = relationship(back_populates="satisfaction")
    customer: Mapped["User"] = relationship(foreign_keys=[customer_id])
    agent: Mapped["User | None"] = relationship(foreign_keys=[agent_id])
