from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.config import settings

from app.models import (
    Notification,
    EmailOutbox,
    Role,
    SLAPolicy,
    Ticket,
    TicketComment,
    TicketHistory,
    User,
)


ACTIVE_TICKET_STATUSES = ("OPEN", "ASSIGNED", "IN_PROGRESS")
WARNING_RATIO = 0.80


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _notification_payload(
    *,
    user_id: int,
    ticket_id: int,
    ticket_no: str,
    priority: str,
    metric: str,
    event: str,
    escalate: bool = False,
    assigned: bool = False,
) -> dict:
    if metric == "first_response" and event == "warning":
        notification_type = "SLA_FIRST_RESPONSE_WARNING"
        title = "工单首次响应即将超时"
        message = (
            f"工单 {ticket_no}（{priority}）的首次响应 SLA 即将到期，"
            "请尽快添加处理评论。"
        )
    elif metric == "first_response":
        notification_type = "SLA_FIRST_RESPONSE_BREACHED"
        title = "工单首次响应 SLA 已超时"
        message = (
            f"工单 {ticket_no}（{priority}）已超过首次响应时限，"
            "请尽快处理并记录响应。"
        )
    elif event == "warning":
        notification_type = "SLA_RESOLUTION_WARNING"
        title = "工单解决时限即将到期"
        message = (
            f"工单 {ticket_no}（{priority}）的首次解决 SLA 即将到期，"
            "请及时推进处理。"
        )
    else:
        notification_type = "SLA_RESOLUTION_BREACHED"
        title = "工单解决 SLA 已超时"
        message = (
            f"工单 {ticket_no}（{priority}）已超过首次解决时限，"
            "请检查处理进度。"
        )

    if escalate and event == "breached":
        label = "首次响应" if metric == "first_response" else "首次解决"
        title = f"SLA 超时升级 · {label}"
        follow_up = "请联系负责人跟进，必要时转派。" if assigned else "请尽快分配负责人。"
        message = f"工单 {ticket_no}（{priority}）已超过{label}时限，{follow_up}"

    return {
        "user_id": user_id,
        "ticket_id": ticket_id,
        "notification_type": notification_type,
        "title": title,
        "message": message,
        "event_key": f"sla:{ticket_id}:{metric}:{event}",
        "link_url": f"/tickets/{ticket_id}",
        "is_read": False,
    }


def generate_sla_notifications(db: Session) -> dict[str, int]:
    """Create idempotent in-app warnings and breach notifications for enabled SLAs.

    Warning notifications are emitted at 80% of the configured calendar-hour target.
    Breach notifications are emitted after the deadline, or when a recorded first
    response / first resolution occurred after its deadline. All DB timestamps are UTC.
    """
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    policies_enabled = int(
        db.scalar(
            select(func.count(SLAPolicy.id)).where(
                SLAPolicy.enabled.is_(True),
                SLAPolicy.first_response_hours.is_not(None),
                SLAPolicy.resolution_hours.is_not(None),
            )
        )
        or 0
    )
    if policies_enabled == 0:
        return {
            "evaluated_tickets": 0,
            "candidate_events": 0,
            "created_notifications": 0,
            "emails_queued": 0,
        }

    first_agent_response = (
        select(
            TicketComment.ticket_id.label("ticket_id"),
            func.min(TicketComment.created_at).label("first_response_at"),
        )
        .join(User, User.id == TicketComment.user_id)
        .join(Role, Role.id == User.role_id)
        .where(Role.code == "AGENT")
        .group_by(TicketComment.ticket_id)
        .subquery()
    )

    first_resolution = (
        select(
            TicketHistory.ticket_id.label("ticket_id"),
            func.min(TicketHistory.created_at).label("first_resolved_at"),
        )
        .where(
            TicketHistory.action_type == "STATUS_CHANGE",
            TicketHistory.field_name == "status",
            func.json_unquote(TicketHistory.new_value) == "RESOLVED",
        )
        .group_by(TicketHistory.ticket_id)
        .subquery()
    )

    statement = (
        select(
            Ticket.id.label("ticket_id"),
            Ticket.ticket_no,
            Ticket.priority,
            Ticket.status,
            Ticket.assignee_id,
            Ticket.created_at,
            SLAPolicy.first_response_hours,
            SLAPolicy.resolution_hours,
            first_agent_response.c.first_response_at,
            first_resolution.c.first_resolved_at,
        )
        .join(
            SLAPolicy,
            SLAPolicy.priority == Ticket.priority,
        )
        .outerjoin(
            first_agent_response,
            first_agent_response.c.ticket_id == Ticket.id,
        )
        .outerjoin(
            first_resolution,
            first_resolution.c.ticket_id == Ticket.id,
        )
        .where(
            Ticket.deleted_at.is_(None),
            SLAPolicy.enabled.is_(True),
            SLAPolicy.first_response_hours.is_not(None),
            SLAPolicy.resolution_hours.is_not(None),
        )
    )

    rows = db.execute(statement).all()
    admin_ids = list(
        db.scalars(
            select(User.id)
            .join(Role, Role.id == User.role_id)
            .where(Role.code == "ADMIN", User.is_active.is_(True))
        ).all()
    )

    notification_rows: list[dict] = []
    candidate_events = 0

    for row in rows:
        created_at = _utc_naive(row.created_at)
        response_at = (
            _utc_naive(row.first_response_at)
            if row.first_response_at is not None
            else None
        )
        resolved_at = (
            _utc_naive(row.first_resolved_at)
            if row.first_resolved_at is not None
            else None
        )

        response_hours = int(row.first_response_hours)
        resolution_hours = int(row.resolution_hours)
        response_deadline = created_at + timedelta(hours=response_hours)
        resolution_deadline = created_at + timedelta(hours=resolution_hours)
        active = row.status in ACTIVE_TICKET_STATUSES

        events: list[tuple[str, str]] = []

        # First response: an actual late response is a breach even if the ticket
        # has since been completed. Pending warnings apply only while active.
        if response_at is not None:
            if response_at > response_deadline:
                events.append(("first_response", "breached"))
        elif active and now_utc >= response_deadline:
            events.append(("first_response", "breached"))
        elif active and now_utc >= created_at + timedelta(
            hours=response_hours * WARNING_RATIO
        ):
            events.append(("first_response", "warning"))

        # Resolution: only active tickets receive pending warnings/breaches.
        # A completed ticket with a recorded late resolution receives a breach.
        if resolved_at is not None:
            if resolved_at > resolution_deadline:
                events.append(("resolution", "breached"))
        elif active and now_utc >= resolution_deadline:
            events.append(("resolution", "breached"))
        elif active and now_utc >= created_at + timedelta(
            hours=resolution_hours * WARNING_RATIO
        ):
            events.append(("resolution", "warning"))

        for metric, event in events:
            candidate_events += 1
            if event == "warning":
                recipients = (
                    [int(row.assignee_id)]
                    if row.assignee_id is not None
                    else admin_ids
                )
            else:
                recipients = list(admin_ids)
                if row.assignee_id is not None:
                    recipients.append(int(row.assignee_id))

            # 已经完成但曾超时的指标保留原有违约记录，不再要求管理员介入。
            pending = response_at is None if metric == "first_response" else resolved_at is None
            for recipient_id in sorted(set(recipients)):
                notification_rows.append(
                    _notification_payload(
                        user_id=recipient_id,
                        ticket_id=int(row.ticket_id),
                        ticket_no=row.ticket_no,
                        priority=row.priority,
                        metric=metric,
                        event=event,
                        escalate=active and pending and recipient_id in admin_ids,
                        assigned=row.assignee_id is not None,
                    )
                )

    created_notifications = 0
    if notification_rows:
        # MySQL INSERT IGNORE + unique(user_id, event_key) makes repeated scans
        # idempotent and protects against overlapping scheduled executions.
        result = db.execute(
            mysql_insert(Notification)
            .values(notification_rows)
            .prefix_with("IGNORE")
        )
        created_notifications = max(int(result.rowcount or 0), 0)

    # Queue an email snapshot for users who have configured an address.
    # The unique event key prevents duplicate mail on repeated SLA scans.
    recipient_ids = sorted({int(item["user_id"]) for item in notification_rows})
    user_emails = {}
    if recipient_ids:
        user_emails = dict(
            db.execute(
                select(User.id, User.email).where(User.id.in_(recipient_ids))
            ).all()
        )

    email_rows: list[dict] = []
    frontend_base = settings.frontend_base_url.rstrip("/")
    for item in notification_rows:
        recipient_email = user_emails.get(int(item["user_id"]))
        if not recipient_email:
            continue
        ticket_url = f"{frontend_base}{item['link_url']}" if item.get("link_url") else frontend_base
        email_rows.append({
            "user_id": int(item["user_id"]),
            "ticket_id": item.get("ticket_id"),
            "recipient_email": recipient_email,
            "subject": f"[FlowDesk] {item['title']}",
            "body_text": (
                f"{item['message']}\n\n"
                f"查看工单：{ticket_url}\n\n"
                "此邮件由 FlowDesk 自动发送，请勿直接回复。"
            ),
            "event_key": f"{item['event_key']}:email:user:{item['user_id']}",
            "status": "PENDING",
            "attempts": 0,
        })

    emails_queued = 0
    if email_rows:
        email_result = db.execute(
            mysql_insert(EmailOutbox).values(email_rows).prefix_with("IGNORE")
        )
        emails_queued = max(int(email_result.rowcount or 0), 0)

    db.commit()

    return {
        "evaluated_tickets": len(rows),
        "candidate_events": candidate_events,
        "created_notifications": created_notifications,
        "emails_queued": emails_queued,
    }
