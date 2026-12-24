"""自定义 UTC 日期区间报表。创建工单队列和首次解决事件采用明确的不同口径。"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Ticket, TicketHistory, User
from app.schemas.ticket_report import ReportPoint, TicketReport
from app.services.dashboard_service import _get_ticket_scope_conditions


def get_ticket_report(db: Session, user: User, start: date, end: date) -> TicketReport:
    lower = datetime.combine(start, time.min)
    upper = datetime.combine(end + timedelta(days=1), time.min)
    conditions = _get_ticket_scope_conditions(user)
    cohort = [*conditions, Ticket.created_at >= lower, Ticket.created_at < upper]
    statuses = dict.fromkeys(("OPEN", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "CLOSED"), 0)
    priorities = dict.fromkeys(("LOW", "NORMAL", "HIGH"), 0)
    for status, priority, count in db.execute(
        select(Ticket.status, Ticket.priority, func.count(Ticket.id))
        .where(*cohort).group_by(Ticket.status, Ticket.priority)
    ):
        statuses[status] += count
        priorities[priority] += count

    points = {
        (start + timedelta(days=i)).isoformat(): ReportPoint(day=start + timedelta(days=i))
        for i in range((end - start).days + 1)
    }
    day = func.date(Ticket.created_at)
    for bucket, count in db.execute(select(day, func.count(Ticket.id)).where(*cohort).group_by(day)):
        points[str(bucket)].created = count

    # 找出全历史中第一次有效的 RESOLVED 事件，再对首次解决时间做区间限制。
    # 从 JSON 标量读取状态（SQLite 用于隔离测试，MySQL 为生产数据库）。
    new_status = (func.json_extract(TicketHistory.new_value, "$")
                  if db.bind.dialect.name == "sqlite"
                  else func.json_unquote(TicketHistory.new_value))
    first = (
        select(Ticket.id.label("ticket_id"), func.min(TicketHistory.created_at).label("at"))
        .join(TicketHistory, TicketHistory.ticket_id == Ticket.id)
        .where(*conditions, TicketHistory.action_type == "STATUS_CHANGE",
               TicketHistory.field_name == "status",
               new_status == "RESOLVED",
               TicketHistory.created_at >= Ticket.created_at,
               TicketHistory.created_at < upper)
        .group_by(Ticket.id).subquery()
    )
    count = 0
    total_hours = 0.0
    for created_at, resolved_at in db.execute(
        select(Ticket.created_at, first.c.at)
        .join(first, Ticket.id == first.c.ticket_id)
        .where(first.c.at >= lower)
        .execution_options(yield_per=500)
    ):
        points[resolved_at.date().isoformat()].first_resolved += 1
        total_hours += (resolved_at - created_at).total_seconds() / 3600
        count += 1

    total = sum(statuses.values())
    completed = statuses["RESOLVED"] + statuses["CLOSED"]
    return TicketReport(
        start=start, end=end, total_created=total, completed_now=completed,
        completion_rate_percent=round(completed / total * 100, 2) if total else None,
        first_resolved=count, average_first_resolution_hours=round(total_hours / count, 2) if count else None,
        status_counts=statuses, priority_counts=priorities, points=list(points.values()),
    )
