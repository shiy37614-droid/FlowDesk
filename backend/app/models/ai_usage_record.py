from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AIUsageRecord(Base):
    """Append-only usage record for successful and failed remote AI requests."""

    __tablename__ = "ai_usage_records"

    __table_args__ = (
        Index("idx_ai_usage_created_at", "created_at"),
        Index("idx_ai_usage_status_created", "status", "created_at"),
        Index("idx_ai_usage_actor_created", "actor_user_id", "created_at"),
        Index("idx_ai_usage_model_created", "model", "created_at"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_0900_ai_ci",
            "comment": "远程 AI API 调用用量与费用记录",
        },
    )

    id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True).with_variant(Integer, "sqlite"),
        ForeignKey("users.id", name="fk_ai_usage_actor", ondelete="SET NULL"),
        nullable=True,
    )
    actor_username: Mapped[str | None] = mapped_column(String(50), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="DeepSeek")
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    request_type: Mapped[str] = mapped_column(String(40), nullable=False, default="TICKET_ASSIST")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("0"))
    usage_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("0"))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    cached_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CNY")
    input_price_per_million: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("0"))
    cached_input_price_per_million: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("0"))
    output_price_per_million: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("0"))
    estimated_cost: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        # Match the existing MySQL DATETIME(0) column without rounding into the next second.
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
        server_default=text("CURRENT_TIMESTAMP"),
    )
