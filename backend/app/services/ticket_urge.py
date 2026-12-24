"""催办只追加历史、通知与审计。每张工单的行锁串行化催办和状态变更。"""
from datetime import datetime, timedelta, timezone
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Notification, Role, Ticket, TicketHistory, User
from app.schemas.ticket import TicketOverview, TicketUrge
from app.services.ticket_service import TicketNotFoundError

URGE_INTERVAL = timedelta(minutes=30)
ACTIVE = ("OPEN", "ASSIGNED", "IN_PROGRESS")


class UrgeUnavailable(Exception):
    pass


class NoRecipient(Exception):
    pass


class UrgeCooldown(Exception):
    def __init__(self, seconds: int):
        self.seconds = seconds


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _remaining(latest: datetime | None, now: datetime) -> int:
    if latest is None:
        return 0
    return max(0, ceil((latest + URGE_INTERVAL - now).total_seconds()))


def ticket_overviews(db: Session, tickets: list[Ticket]) -> list[TicketOverview]:
    """只对已通过权限过滤的当前页做一次聚合。"""
    if not tickets:
        return []
    rows = db.execute(
        select(TicketHistory.ticket_id, func.count(), func.max(TicketHistory.created_at))
        .where(TicketHistory.ticket_id.in_([t.id for t in tickets]), TicketHistory.action_type == "URGE")
        .group_by(TicketHistory.ticket_id)
    )
    stats = {key: (count, at) for key, count, at in rows}
    now = _now()
    result = []
    for ticket in tickets:
        count, latest = stats.get(ticket.id, (0, None))
        item = TicketOverview.model_validate(ticket)
        item.urge_count = count
        item.urge_retry_after = _remaining(latest, now)
        result.append(item)
    return result


def _recipients(db: Session, assignee_id: int | None) -> tuple[list[int], str]:
    active = select(User.id).join(Role, Role.id == User.role_id).where(User.is_active.is_(True))
    if assignee_id is not None:
        agent = db.scalar(active.where(User.id == assignee_id, Role.code == "AGENT").with_for_update(read=True))
        if agent is not None:
            return [agent], "AGENT"
    admins = list(db.scalars(active.where(Role.code == "ADMIN").order_by(User.id).with_for_update(read=True)))
    if not admins:
        raise NoRecipient()
    return admins, "ADMIN"


def urge_ticket(
    db: Session, ticket_id: int, data: TicketUrge, actor: User,
    *, ip_address: str | None = None, user_agent: str | None = None,
) -> TicketOverview:
    try:
        if actor.role.code != "USER":
            raise UrgeUnavailable()
        ticket = db.scalar(
            select(Ticket)
            .where(Ticket.id == ticket_id, Ticket.creator_id == actor.id, Ticket.deleted_at.is_(None))
            .with_for_update().execution_options(populate_existing=True)
        )
        if ticket is None:
            raise TicketNotFoundError()
        if ticket.status not in ACTIVE:
            raise UrgeUnavailable()

        # MySQL 的身份查询可能已建立快照。锁定读才能看见等待期间提交的上一条催办。
        dates = list(db.scalars(
            select(TicketHistory.created_at)
            .where(TicketHistory.ticket_id == ticket_id, TicketHistory.action_type == "URGE")
            .with_for_update()
        ))
        wait = _remaining(max(dates, default=None), _now())
        if wait:
            raise UrgeCooldown(wait)

        recipients, target = _recipients(db, ticket.assignee_id)
        count = len(dates) + 1
        sent = _now().replace(microsecond=0)
        history = TicketHistory(
            ticket_id=ticket_id, operator_id=actor.id, action_type="URGE",
            field_name="urge_reason", old_value=None, new_value=data.reason, created_at=sent,
        )
        db.add(history)
        db.flush()
        for recipient in recipients:
            instruction = "请查看催办原因并跟进。" if target == "AGENT" else "请核对负责人并安排跟进。"
            db.add(Notification(
                user_id=recipient, ticket_id=ticket_id, notification_type="TICKET_URGED",
                title="收到工单催办", message=f"工单 {ticket.ticket_no} 收到第 {count} 次催办，{instruction}",
                event_key=f"ticket:{ticket_id}:urge:{history.id}", link_url=f"/tickets/{ticket_id}",
            ))
        db.add(AuditLog(
            actor_user_id=actor.id, actor_username=actor.username, actor_role="USER",
            action="ticket.urged", resource_type="ticket", resource_id=str(ticket_id),
            description=f"催办工单 {ticket.ticket_no}（第 {count} 次）",
            details={"history_id": history.id, "urge_count": count, "recipient_role": target,
                     "recipient_count": len(recipients), "status": ticket.status},
            ip_address=ip_address, user_agent=user_agent,
        ))
        receipt = TicketOverview.model_validate(ticket)
        receipt.urge_count = count
        receipt.urge_retry_after = _remaining(sent, _now())
        db.commit()
        return receipt
    except Exception:
        db.rollback()
        raise
