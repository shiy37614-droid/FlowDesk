from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import and_, case, desc, func, select
from sqlalchemy.orm import Session

from app.models import Role, Ticket, TicketHistory, User
from app.schemas.dashboard import (
    DashboardAgentWorkload,
    DashboardAnalyticsResponse,
    DashboardBacklogMetrics,
    DashboardEfficiencyMetrics,
    DashboardPeriod,
    DashboardPriorityCounts,
    DashboardStatusCounts,
    DashboardSummaryResponse,
    DashboardTrendPoint,
    DashboardTrendResponse,
)


# ============================================
# FlowDesk Dashboard Service
# ============================================


class UnsupportedDashboardRoleError(Exception):
    """当前用户角色不支持访问 Dashboard。"""


def _get_ticket_scope_conditions(current_user: User) -> list:
    """返回当前用户可以统计的有效工单范围。"""

    role = current_user.role
    role_code = (
        role.code.strip().upper()
        if role is not None and isinstance(role.code, str)
        else None
    )

    conditions = [Ticket.deleted_at.is_(None)]

    if role_code == "ADMIN":
        pass
    elif role_code == "AGENT":
        conditions.append(Ticket.assignee_id == current_user.id)
    elif role_code == "USER":
        conditions.append(Ticket.creator_id == current_user.id)
    else:
        raise UnsupportedDashboardRoleError("Unsupported dashboard role")

    return conditions


# ============================================
# 1. Dashboard summary
# ============================================


def get_dashboard_summary(
    db: Session,
    current_user: User,
) -> DashboardSummaryResponse:
    conditions = _get_ticket_scope_conditions(current_user)

    statement = select(
        func.count(Ticket.id).label("total_tickets"),
        func.count(case((Ticket.status == "OPEN", Ticket.id))).label("open_count"),
        func.count(case((Ticket.status == "ASSIGNED", Ticket.id))).label("assigned_count"),
        func.count(case((Ticket.status == "IN_PROGRESS", Ticket.id))).label("in_progress_count"),
        func.count(case((Ticket.status == "RESOLVED", Ticket.id))).label("resolved_count"),
        func.count(case((Ticket.status == "CLOSED", Ticket.id))).label("closed_count"),
        func.count(case((Ticket.priority == "LOW", Ticket.id))).label("low_count"),
        func.count(case((Ticket.priority == "NORMAL", Ticket.id))).label("normal_count"),
        func.count(case((Ticket.priority == "HIGH", Ticket.id))).label("high_count"),
    ).where(*conditions)

    result = db.execute(statement).one()

    return DashboardSummaryResponse(
        total_tickets=int(result.total_tickets or 0),
        status_counts=DashboardStatusCounts(
            open=int(result.open_count or 0),
            assigned=int(result.assigned_count or 0),
            in_progress=int(result.in_progress_count or 0),
            resolved=int(result.resolved_count or 0),
            closed=int(result.closed_count or 0),
        ),
        priority_counts=DashboardPriorityCounts(
            low=int(result.low_count or 0),
            normal=int(result.normal_count or 0),
            high=int(result.high_count or 0),
        ),
    )


# ============================================
# 2. Dashboard trends
# ============================================


def _get_period_bounds(period: DashboardPeriod) -> tuple[datetime, datetime, bool]:
    """返回 UTC 时间范围及是否按小时分桶。结束时间采用左闭右开。"""

    now = datetime.now(timezone.utc)
    today = now.date()

    if period == "today":
        start_date = today
        end_date = today + timedelta(days=1)
        hourly = True
    elif period == "week":
        start_date = today - timedelta(days=today.weekday())
        end_date = start_date + timedelta(days=7)
        hourly = False
    else:
        start_date = date(today.year, today.month, 1)
        if today.month == 12:
            end_date = date(today.year + 1, 1, 1)
        else:
            end_date = date(today.year, today.month + 1, 1)
        hourly = False

    start_at = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(end_date, time.min, tzinfo=timezone.utc)
    return start_at, end_at, hourly


def _bucket_expression(column, hourly: bool):
    if hourly:
        # MySQL DATE_FORMAT：按 UTC 小时聚合。
        return func.date_format(column, "%Y-%m-%d %H:00:00")

    # MySQL DATE：按 UTC 日期聚合。
    return func.date(column)


def _normalize_bucket(value, hourly: bool) -> datetime:
    if isinstance(value, datetime):
        normalized = value
    elif isinstance(value, date):
        normalized = datetime.combine(value, time.min)
    elif isinstance(value, str):
        fmt = "%Y-%m-%d %H:%M:%S" if hourly else "%Y-%m-%d"
        normalized = datetime.strptime(value, fmt)
    else:
        raise ValueError(f"Unsupported trend bucket value: {value!r}")

    if normalized.tzinfo is None:
        return normalized.replace(tzinfo=timezone.utc)

    return normalized.astimezone(timezone.utc)


def get_dashboard_trends(
    db: Session,
    current_user: User,
    period: DashboardPeriod = "week",
) -> DashboardTrendResponse:
    """统计当前用户可见工单的创建量及进入已解决状态的操作次数。"""

    conditions = _get_ticket_scope_conditions(current_user)
    start_at, end_at, hourly = _get_period_bounds(period)
    start_naive = start_at.replace(tzinfo=None)
    end_naive = end_at.replace(tzinfo=None)

    # 预先创建完整时间轴；没有数据的时间桶也返回 0。
    step = timedelta(hours=1) if hourly else timedelta(days=1)
    points_by_bucket: dict[datetime, dict[str, int]] = {}
    cursor = start_at

    while cursor < end_at:
        points_by_bucket[cursor] = {
            "created_count": 0,
            "resolved_count": 0,
        }
        cursor += step

    created_bucket = _bucket_expression(Ticket.created_at, hourly)
    created_statement = (
        select(
            created_bucket.label("bucket"),
            func.count(Ticket.id).label("ticket_count"),
        )
        .where(
            *conditions,
            Ticket.created_at >= start_naive,
            Ticket.created_at < end_naive,
        )
        .group_by(created_bucket)
    )

    for row in db.execute(created_statement):
        bucket_start = _normalize_bucket(row.bucket, hourly)
        if bucket_start in points_by_bucket:
            points_by_bucket[bucket_start]["created_count"] = int(row.ticket_count or 0)

    # resolved_count 统计状态历史中“变更为 RESOLVED”的次数，
    # 不用 updated_at 推测解决时间，也不把当前状态当作历史事件。
    resolved_bucket = _bucket_expression(TicketHistory.created_at, hourly)
    resolved_statement = (
        select(
            resolved_bucket.label("bucket"),
            func.count(TicketHistory.id).label("resolved_count"),
        )
        .join(Ticket, Ticket.id == TicketHistory.ticket_id)
        .where(
            *conditions,
            TicketHistory.created_at >= start_naive,
            TicketHistory.created_at < end_naive,
            TicketHistory.action_type == "STATUS_CHANGE",
            TicketHistory.field_name == "status",
            func.json_unquote(TicketHistory.new_value) == "RESOLVED",
        )
        .group_by(resolved_bucket)
    )

    for row in db.execute(resolved_statement):
        bucket_start = _normalize_bucket(row.bucket, hourly)
        if bucket_start in points_by_bucket:
            points_by_bucket[bucket_start]["resolved_count"] = int(row.resolved_count or 0)

    points: list[DashboardTrendPoint] = []
    for bucket_start, counts in points_by_bucket.items():
        if period == "today":
            label = bucket_start.strftime("%H:00")
        elif period == "month":
            label = bucket_start.strftime("%d")
        else:
            label = bucket_start.strftime("%m-%d")

        points.append(
            DashboardTrendPoint(
                bucket_start=bucket_start,
                label=label,
                created_count=counts["created_count"],
                resolved_count=counts["resolved_count"],
            )
        )

    total_created = sum(point.created_count for point in points)
    total_resolved = sum(point.resolved_count for point in points)

    return DashboardTrendResponse(
        period=period,
        timezone="UTC",
        start_at=start_at,
        end_at=end_at,
        total_created=total_created,
        total_resolved=total_resolved,
        points=points,
    )


# ============================================
# 3. Operational analytics
# ============================================


def _get_role_code(current_user: User) -> str | None:
    role = current_user.role
    if role is None or not isinstance(role.code, str):
        return None
    return role.code.strip().upper()


def _get_first_resolution_durations(
    db: Session,
    ticket_conditions: list,
) -> list[float]:
    """返回每张可见工单从创建到首次进入 RESOLVED 的小时数。

    每张工单只取最早一次 RESOLVED 状态历史；重新打开后的再次解决
    不会重复计入首次解决耗时。
    """

    first_resolution = (
        select(
            TicketHistory.ticket_id.label("ticket_id"),
            func.min(TicketHistory.created_at).label("first_resolved_at"),
        )
        .where(
            TicketHistory.ticket_id.in_(
                select(Ticket.id).where(*ticket_conditions)
            ),
            TicketHistory.action_type == "STATUS_CHANGE",
            TicketHistory.field_name == "status",
            func.json_unquote(TicketHistory.new_value) == "RESOLVED",
        )
        .group_by(TicketHistory.ticket_id)
        .subquery()
    )

    statement = (
        select(
            Ticket.created_at,
            first_resolution.c.first_resolved_at,
        )
        .join(
            first_resolution,
            first_resolution.c.ticket_id == Ticket.id,
        )
        .where(*ticket_conditions)
    )

    durations: list[float] = []
    for row in db.execute(statement):
        created_at = row.created_at
        resolved_at = row.first_resolved_at

        # MySQL DATETIME is stored as UTC-naive in this project.
        if created_at.tzinfo is not None:
            created_at = created_at.replace(tzinfo=None)
        if resolved_at.tzinfo is not None:
            resolved_at = resolved_at.replace(tzinfo=None)

        elapsed_hours = (resolved_at - created_at).total_seconds() / 3600
        # 防御异常历史时间，避免负耗时污染平均值。
        if elapsed_hours >= 0:
            durations.append(elapsed_hours)

    return durations


def _get_agent_workload(
    db: Session,
    current_user: User,
    role_code: str,
) -> list[DashboardAgentWorkload]:
    """管理员查看全部 Agent；Agent 仅查看自己；USER 不返回 Agent 榜单。"""

    if role_code == "USER":
        return []

    resolved_history_conditions = [
        Ticket.deleted_at.is_(None),
        Ticket.assignee_id == TicketHistory.operator_id,
        Role.code == "AGENT",
        TicketHistory.action_type == "STATUS_CHANGE",
        TicketHistory.field_name == "status",
        func.json_unquote(TicketHistory.new_value) == "RESOLVED",
    ]
    if role_code == "AGENT":
        resolved_history_conditions.append(
            TicketHistory.operator_id == current_user.id
        )

    resolved_by_agent = (
        select(
            TicketHistory.operator_id.label("agent_id"),
            func.count(func.distinct(TicketHistory.ticket_id)).label("resolved_tickets"),
        )
        .join(Ticket, Ticket.id == TicketHistory.ticket_id)
        .join(User, User.id == TicketHistory.operator_id)
        .join(Role, Role.id == User.role_id)
        .where(*resolved_history_conditions)
        .group_by(TicketHistory.operator_id)
        .subquery()
    )

    active_count = func.count(
        case((Ticket.status.in_(("ASSIGNED", "IN_PROGRESS")), Ticket.id))
    )
    completed_count = func.count(
        case((Ticket.status.in_(("RESOLVED", "CLOSED")), Ticket.id))
    )
    resolved_count = func.coalesce(resolved_by_agent.c.resolved_tickets, 0)

    conditions = [Role.code == "AGENT"]
    if role_code == "AGENT":
        conditions.append(User.id == current_user.id)

    statement = (
        select(
            User.id.label("agent_id"),
            User.display_name.label("display_name"),
            func.count(Ticket.id).label("assigned_tickets"),
            active_count.label("active_tickets"),
            completed_count.label("completed_tickets"),
            resolved_count.label("resolved_tickets"),
        )
        .select_from(User)
        .join(Role, Role.id == User.role_id)
        .outerjoin(
            Ticket,
            and_(
                Ticket.assignee_id == User.id,
                Ticket.deleted_at.is_(None),
            ),
        )
        .outerjoin(
            resolved_by_agent,
            resolved_by_agent.c.agent_id == User.id,
        )
        .where(*conditions)
        .group_by(
            User.id,
            User.display_name,
            resolved_by_agent.c.resolved_tickets,
        )
        .order_by(
            desc(resolved_count),
            desc(active_count),
            desc(func.count(Ticket.id)),
            User.display_name.asc(),
        )
        .limit(10)
    )

    rows = db.execute(statement).all()
    return [
        DashboardAgentWorkload(
            agent_id=int(row.agent_id),
            display_name=row.display_name,
            assigned_tickets=int(row.assigned_tickets or 0),
            active_tickets=int(row.active_tickets or 0),
            completed_tickets=int(row.completed_tickets or 0),
            resolved_tickets=int(row.resolved_tickets or 0),
        )
        for row in rows
    ]


def get_dashboard_analytics(
    db: Session,
    current_user: User,
) -> DashboardAnalyticsResponse:
    """汇总解决效率、当前积压和 Agent 工作量。

    所有工单指标沿用 Dashboard 的角色范围和逻辑删除过滤。
    积压年龄按工单创建时间计算；SLA 规则需由业务方另行配置，
    本接口不会擅自把积压年龄解释为 SLA 违约。
    """

    conditions = _get_ticket_scope_conditions(current_user)
    role_code = _get_role_code(current_user)

    # 解决率采用当前状态口径：RESOLVED + CLOSED / 当前可见有效工单。
    summary_statement = select(
        func.count(Ticket.id).label("total_tickets"),
        func.count(
            case((Ticket.status.in_(("RESOLVED", "CLOSED")), Ticket.id))
        ).label("completed_tickets"),
    ).where(*conditions)
    summary_row = db.execute(summary_statement).one()

    total_tickets = int(summary_row.total_tickets or 0)
    completed_tickets = int(summary_row.completed_tickets or 0)
    resolution_rate = (
        round(completed_tickets / total_tickets * 100, 2)
        if total_tickets > 0
        else 0.0
    )

    durations = _get_first_resolution_durations(db, conditions)
    average_first_resolution_hours = (
        round(sum(durations) / len(durations), 2)
        if durations
        else None
    )

    # 积压仅包含 OPEN、ASSIGNED、IN_PROGRESS；年龄按 created_at 计算。
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff_24h = now_utc - timedelta(hours=24)
    cutoff_72h = now_utc - timedelta(hours=72)
    backlog_conditions = [
        *conditions,
        Ticket.status.in_(("OPEN", "ASSIGNED", "IN_PROGRESS")),
    ]

    backlog_statement = select(
        func.count(Ticket.id).label("total_backlog"),
        func.count(case((Ticket.status == "OPEN", Ticket.id))).label("open_count"),
        func.count(case((Ticket.status == "ASSIGNED", Ticket.id))).label("assigned_count"),
        func.count(case((Ticket.status == "IN_PROGRESS", Ticket.id))).label("in_progress_count"),
        func.count(case((Ticket.created_at >= cutoff_24h, Ticket.id))).label("under_24_hours"),
        func.count(
            case((
                and_(Ticket.created_at < cutoff_24h, Ticket.created_at >= cutoff_72h),
                Ticket.id,
            ))
        ).label("from_24_to_72_hours"),
        func.count(case((Ticket.created_at < cutoff_72h, Ticket.id))).label("over_72_hours"),
        func.min(Ticket.created_at).label("oldest_created_at"),
    ).where(*backlog_conditions)

    backlog_row = db.execute(backlog_statement).one()
    oldest_created_at = backlog_row.oldest_created_at
    oldest_ticket_hours = None
    if oldest_created_at is not None:
        if oldest_created_at.tzinfo is not None:
            oldest_created_at = oldest_created_at.replace(tzinfo=None)
        oldest_ticket_hours = round(
            max(0.0, (now_utc - oldest_created_at).total_seconds() / 3600),
            2,
        )

    agent_workload = _get_agent_workload(
        db=db,
        current_user=current_user,
        role_code=role_code or "",
    )

    return DashboardAnalyticsResponse(
        efficiency=DashboardEfficiencyMetrics(
            total_tickets=total_tickets,
            completed_tickets=completed_tickets,
            resolution_rate_percent=resolution_rate,
            first_resolved_tickets=len(durations),
            average_first_resolution_hours=average_first_resolution_hours,
        ),
        backlog=DashboardBacklogMetrics(
            total_backlog=int(backlog_row.total_backlog or 0),
            open_count=int(backlog_row.open_count or 0),
            assigned_count=int(backlog_row.assigned_count or 0),
            in_progress_count=int(backlog_row.in_progress_count or 0),
            under_24_hours=int(backlog_row.under_24_hours or 0),
            from_24_to_72_hours=int(backlog_row.from_24_to_72_hours or 0),
            over_72_hours=int(backlog_row.over_72_hours or 0),
            oldest_ticket_hours=oldest_ticket_hours,
        ),
        agent_workload=agent_workload,
    )
