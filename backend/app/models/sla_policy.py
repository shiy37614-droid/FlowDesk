from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SLAPolicy(Base):
    """Configurable calendar-hour SLA targets for each ticket priority."""

    __tablename__ = "sla_policies"

    __table_args__ = (
        UniqueConstraint("priority", name="uk_sla_policies_priority"),
        CheckConstraint(
            "first_response_hours IS NULL OR first_response_hours > 0",
            name="chk_sla_first_response_positive",
        ),
        CheckConstraint(
            "resolution_hours IS NULL OR resolution_hours > 0",
            name="chk_sla_resolution_positive",
        ),
        CheckConstraint(
            "enabled = 0 OR (first_response_hours IS NOT NULL AND resolution_hours IS NOT NULL)",
            name="chk_sla_enabled_targets_required",
        ),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_0900_ai_ci",
            "comment": "工单 SLA 时限策略",
        },
    )

    id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        primary_key=True,
        autoincrement=True,
        comment="SLA策略ID",
    )

    priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="工单优先级",
    )

    first_response_hours: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="首次响应时限（自然小时）",
    )

    resolution_hours: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="首次解决时限（自然小时）",
    )

    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("0"),
        comment="是否启用该优先级 SLA",
    )

    updated_by_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey(
            "users.id",
            name="fk_sla_policies_updated_by",
            ondelete="SET NULL",
            onupdate="RESTRICT",
        ),
        nullable=True,
        comment="最近修改人",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )
