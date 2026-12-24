from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session, aliased

from app.models import Role, SLAPolicy, Ticket, TicketComment, TicketHistory, User
from app.schemas.sla import (
    SLAOverviewResponse,
    SLAPolicyRead,
    SLAPolicyUpdate,
    SLATicketItem,
)


class UnsupportedSLARoleError(Exception):
    """当前用户角色不支持访问 SLA 数据。"""


class SLAPolicyNotFoundError(Exception):
    """指定优先级的 SLA 策略不存在。"""


def _ticket_scope_conditions(current_user: User) -> list:
    role = current_user.role
    role_code = (
        role.code.strip().upper()
        if role is not None and isinstance(role.code, str)
        else None
    )

    conditions = [Ticket.deleted_at.is_(None)]
    if role_code == "ADMIN":
        return conditions
    if role_code == "AGENT":
        return [*conditions, Ticket.assignee_id == current_user.id]
    if role_code == "USER":
        return [*conditions, Ticket.creator_id == current_user.id]

    raise UnsupportedSLARoleError("Unsupported role for SLA access")


def list_sla_policies(db: Session) -> list[SLAPolicyRead]:
    priority_order = case(
        (SLAPolicy.priority == "HIGH", 1),
        (SLAPolicy.priority == "NORMAL", 2),
        (SLAPolicy.priority == "LOW", 3),
        else_=4,
    )
    rows = db.scalars(
        select(SLAPolicy).order_by(priority_order, SLAPolicy.id)
    ).all()
    return [SLAPolicyRead.model_validate(row) for row in rows]


def update_sla_policy(
    db: Session,
    priority: str,
    payload: SLAPolicyUpdate,
    current_user: User,
) -> SLAPolicyRead:
    policy = db.scalar(
        select(SLAPolicy)
        .where(SLAPolicy.priority == priority)
        .with_for_update()
    )
    if policy is None:
        raise SLAPolicyNotFoundError("SLA policy not found; run the SLA SQL setup script first")

    try:
        policy.first_response_hours = payload.first_response_hours
        policy.resolution_hours = payload.resolution_hours
        policy.enabled = payload.enabled
        policy.updated_by_id = current_user.id
        db.commit()
        db.refresh(policy)
        return SLAPolicyRead.model_validate(policy)
    except Exception:
        db.rollback()
        raise


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _utc_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _evaluate_status(
    event_at: datetime | None,
    deadline_at: datetime,
    now_utc: datetime,
) -> str:
    if event_at is not None:
        return "MET" if _utc_naive(event_at) <= deadline_at else "BREACHED"
    return "BREACHED" if now_utc > deadline_at else "PENDING"


def get_sla_overview(
    db: Session,
    current_user: User,
) -> SLAOverviewResponse:
    """Return current active tickets and their configured calendar-hour SLA state.

    First response means the first comment written by a user whose current role is
    AGENT. Resolution means the first STATUS_CHANGE history entry to RESOLVED.
    All stored timestamps are treated as UTC, consistent with the DB session.
    """

    scope = _ticket_scope_conditions(current_user)
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    enabled_policy_count = int(
        db.scalar(
            select(func.count(SLAPolicy.id)).where(
                SLAPolicy.enabled.is_(True),
                SLAPolicy.first_response_hours.is_not(None),
                SLAPolicy.resolution_hours.is_not(None),
            )
        )
        or 0
    )

    visible_ticket_ids = select(Ticket.id).where(*scope)

    first_agent_response = (
        select(
            TicketComment.ticket_id.label("ticket_id"),
            func.min(TicketComment.created_at).label("first_response_at"),
        )
        .join(User, User.id == TicketComment.user_id)
        .join(Role, Role.id == User.role_id)
        .where(
            TicketComment.ticket_id.in_(visible_ticket_ids),
            Role.code == "AGENT",
        )
        .group_by(TicketComment.ticket_id)
        .subquery()
    )

    first_resolution = (
        select(
            TicketHistory.ticket_id.label("ticket_id"),
            func.min(TicketHistory.created_at).label("first_resolved_at"),
        )
        .where(
            TicketHistory.ticket_id.in_(visible_ticket_ids),
            TicketHistory.action_type == "STATUS_CHANGE",
            TicketHistory.field_name == "status",
            func.json_unquote(TicketHistory.new_value) == "RESOLVED",
        )
        .group_by(TicketHistory.ticket_id)
        .subquery()
    )

    Assignee = aliased(User)
    statement = (
        select(
            Ticket.id.label("ticket_id"),
            Ticket.ticket_no,
            Ticket.title,
            Ticket.priority,
            Ticket.status,
            Ticket.created_at,
            Assignee.display_name.label("assignee_name"),
            SLAPolicy.first_response_hours,
            SLAPolicy.resolution_hours,
            first_agent_response.c.first_response_at,
            first_resolution.c.first_resolved_at,
        )
        .join(
            SLAPolicy,
            and_(
                SLAPolicy.priority == Ticket.priority,
                SLAPolicy.enabled.is_(True),
                SLAPolicy.first_response_hours.is_not(None),
                SLAPolicy.resolution_hours.is_not(None),
            ),
        )
        .outerjoin(Assignee, Assignee.id == Ticket.assignee_id)
        .outerjoin(
            first_agent_response,
            first_agent_response.c.ticket_id == Ticket.id,
        )
        .outerjoin(
            first_resolution,
            first_resolution.c.ticket_id == Ticket.id,
        )
        .where(
            *scope,
            Ticket.status.in_(("OPEN", "ASSIGNED", "IN_PROGRESS")),
        )
        .order_by(Ticket.created_at.asc(), Ticket.id.asc())
    )

    rows = db.execute(statement).all()
    items: list[SLATicketItem] = []
    response_breached_count = 0
    resolution_breached_count = 0
    overdue_ticket_ids: set[int] = set()

    for row in rows:
        created_at = _utc_naive(row.created_at)
        first_response_at = (
            _utc_naive(row.first_response_at)
            if row.first_response_at is not None
            else None
        )
        first_resolved_at = (
            _utc_naive(row.first_resolved_at)
            if row.first_resolved_at is not None
            else None
        )

        response_deadline = created_at + timedelta(hours=int(row.first_response_hours))
        resolution_deadline = created_at + timedelta(hours=int(row.resolution_hours))
        response_status = _evaluate_status(first_response_at, response_deadline, now_utc)
        resolution_status = _evaluate_status(first_resolved_at, resolution_deadline, now_utc)

        if response_status == "BREACHED":
            response_breached_count += 1
            overdue_ticket_ids.add(int(row.ticket_id))
        if resolution_status == "BREACHED":
            resolution_breached_count += 1
            overdue_ticket_ids.add(int(row.ticket_id))

        items.append(
            SLATicketItem(
                ticket_id=int(row.ticket_id),
                ticket_no=row.ticket_no,
                title=row.title,
                priority=row.priority,
                status=row.status,
                assignee_name=row.assignee_name,
                created_at=_utc_aware(created_at),
                first_response_at=_utc_aware(first_response_at),
                first_resolved_at=_utc_aware(first_resolved_at),
                response_deadline_at=_utc_aware(response_deadline),
                resolution_deadline_at=_utc_aware(resolution_deadline),
                response_status=response_status,
                resolution_status=resolution_status,
            )
        )

    # Show tickets with breaches first, then oldest tickets.
    items.sort(
        key=lambda item: (
            0 if item.response_status == "BREACHED" or item.resolution_status == "BREACHED" else 1,
            item.created_at,
            item.ticket_id,
        )
    )

    return SLAOverviewResponse(
        timezone="UTC",
        enabled_policy_count=enabled_policy_count,
        monitored_ticket_count=len(items),
        response_breached_count=response_breached_count,
        resolution_breached_count=resolution_breached_count,
        overdue_ticket_count=len(overdue_ticket_ids),
        tickets=items,
    )
