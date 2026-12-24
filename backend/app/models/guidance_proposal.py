from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, JSON, String, text
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class GuidanceProposal(Base):
    __tablename__ = "ai_guidance_proposals"
    __table_args__ = (
        Index("idx_ai_guidance_proposals_created", "created_at"),
        Index("idx_ai_guidance_proposals_ticket", "ticket_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"},
    )

    proposal_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    adopted_at: Mapped[datetime | None] = mapped_column(DateTime)

    # Detail fields are nullable so older proposal receipts remain valid.
    ticket_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"), nullable=True,
    )
    generated_by_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"), nullable=True,
    )
    previous_values: Mapped[dict[str, int | str] | None] = mapped_column(
        JSON(none_as_null=True), nullable=True,
    )
    suggested_changes: Mapped[dict[str, int | str] | None] = mapped_column(
        JSON(none_as_null=True), nullable=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    adopted_by_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"), nullable=True,
    )
