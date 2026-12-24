"""管理员逻辑删除工单，不物理删除任何业务数据。"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Ticket, TicketHistory, User
from app.services.ticket_service import TicketNotFoundError


class TicketDeletionForbiddenError(Exception):
    """当前用户没有删除工单的权限。"""


def delete_ticket(
    db: Session,
    ticket_id: int,
    actor: User,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    """标记删除，并将业务历史与系统审计一并提交；重复删除无副作用。"""
    try:
        if actor.role is None or actor.role.code != "ADMIN" or not actor.is_active:
            raise TicketDeletionForbiddenError()

        # 不过滤 deleted_at：等待行锁后必须读到最新删除标记，才能保证幂等。
        ticket = db.scalar(
            select(Ticket)
            .where(Ticket.id == ticket_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if ticket is None:
            raise TicketNotFoundError("Ticket not found")

        if ticket.deleted_at is not None:
            # 结束事务、释放行锁；不刷新删除时间，也不新增审计。
            db.commit()
            return

        # 数据库 DATETIME 为无时区、秒精度 UTC；JSON 中明确标记时区。
        deleted_at = datetime.now(timezone.utc).replace(microsecond=0)
        timestamp = deleted_at.isoformat().replace("+00:00", "Z")
        ticket.deleted_at = deleted_at.replace(tzinfo=None)

        db.add(TicketHistory(
            ticket_id=ticket.id,
            operator_id=actor.id,
            action_type="TICKET_DELETED",
            field_name="deleted_at",
            old_value=None,
            new_value=timestamp,
        ))
        db.add(AuditLog(
            actor_user_id=actor.id,
            actor_username=actor.username,
            actor_role=actor.role.code,
            action="ticket.deleted",
            resource_type="ticket",
            resource_id=str(ticket.id),
            description=f"逻辑删除工单 {ticket.ticket_no}",
            details={"deleted_at": timestamp},
            ip_address=ip_address,
            user_agent=user_agent,
        ))
        # 与工单状态一起提交；任何写入失败都不能留下半成品。
        db.flush()
        db.commit()
    except Exception:
        db.rollback()
        raise
