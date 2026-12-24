from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import Role, SLAPolicy, Ticket, TicketComment, TicketHistory, User
from app.schemas.agent_performance import (
    AgentPerformanceItem,
    AgentPerformanceMetrics,
    AgentPerformanceOverviewResponse,
    AgentPerformancePeriod,
    AgentPerformanceScore,
    AgentPerformanceScoreComponent,
    AgentPerformanceScoreSummary,
    AgentPerformanceSummary,
    MyAgentPerformanceResponse,
)


class UnsupportedAgentPerformanceRoleError(Exception):
    """The current user cannot access Agent performance data."""


def _period_bounds(period: AgentPerformancePeriod) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    today = now.date()

    if period == "today":
        start_date = today
        end_date = today + timedelta(days=1)
    elif period == "week":
        start_date = today - timedelta(days=today.weekday())
        end_date = start_date + timedelta(days=7)
    else:
        start_date = date(today.year, today.month, 1)
        if today.month == 12:
            end_date = date(today.year + 1, 1, 1)
        else:
            end_date = date(today.year, today.month + 1, 1)

    return (
        datetime.combine(start_date, time.min, tzinfo=timezone.utc),
        datetime.combine(end_date, time.min, tzinfo=timezone.utc),
    )


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def _new_accumulator() -> dict[str, Any]:
    return {
        "assigned_ticket_ids": set(),
        "active_tickets": 0,
        "response_durations_minutes": [],
        "first_resolved_durations_hours": [],
        "response_sla_evaluated": 0,
        "response_sla_met": 0,
        "resolution_sla_evaluated": 0,
        "resolution_sla_met": 0,
        "response_efficiency_scores": [],
        "resolution_efficiency_scores": [],
    }


def _percentage(met: int, evaluated: int) -> float | None:
    if evaluated == 0:
        return None
    return round(met / evaluated * 100, 2)


def _metrics_from_accumulator(acc: dict[str, Any]) -> AgentPerformanceMetrics:
    response_durations = acc["response_durations_minutes"]
    resolution_durations = acc["first_resolved_durations_hours"]
    response_evaluated = acc["response_sla_evaluated"]
    response_met = acc["response_sla_met"]
    resolution_evaluated = acc["resolution_sla_evaluated"]
    resolution_met = acc["resolution_sla_met"]

    return AgentPerformanceMetrics(
        assigned_tickets=len(acc["assigned_ticket_ids"]),
        active_tickets=acc["active_tickets"],
        first_response_tickets=len(response_durations),
        average_first_response_minutes=(
            round(sum(response_durations) / len(response_durations), 2)
            if response_durations else None
        ),
        first_resolved_tickets=len(resolution_durations),
        average_first_resolution_hours=(
            round(sum(resolution_durations) / len(resolution_durations), 2)
            if resolution_durations else None
        ),
        response_sla_evaluated_tickets=response_evaluated,
        response_sla_met_tickets=response_met,
        response_sla_rate_percent=_percentage(response_met, response_evaluated),
        resolution_sla_evaluated_tickets=resolution_evaluated,
        resolution_sla_met_tickets=resolution_met,
        resolution_sla_rate_percent=_percentage(resolution_met, resolution_evaluated),
    )


SCORE_COMPONENT_WEIGHTS = {
    "response_sla": 25,
    "resolution_sla": 25,
    "response_efficiency": 15,
    "resolution_efficiency": 15,
    "workload": 20,
}


def _average(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _score_grade(score: float | None) -> str | None:
    if score is None:
        return None
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    return "D"


def _score_from_accumulator(
    acc: dict[str, Any],
    team_max_resolved_tickets: int,
) -> AgentPerformanceScore:
    """Build an explainable 100-point score from measurable period events.

    Missing dimensions are excluded and the remaining weights are normalized.
    No overall score is issued until at least one SLA-evaluable first event exists.
    """
    response_sla = _percentage(
        acc["response_sla_met"], acc["response_sla_evaluated"]
    )
    resolution_sla = _percentage(
        acc["resolution_sla_met"], acc["resolution_sla_evaluated"]
    )
    response_efficiency = _average(acc["response_efficiency_scores"])
    resolution_efficiency = _average(acc["resolution_efficiency_scores"])
    resolved_count = len(acc["first_resolved_durations_hours"])
    workload = (
        round(min(100.0, resolved_count / team_max_resolved_tickets * 100), 2)
        if team_max_resolved_tickets > 0 else None
    )

    definitions = [
        ("response_sla", "首次响应 SLA 达标率", response_sla, acc["response_sla_evaluated"]),
        ("resolution_sla", "首次解决 SLA 达标率", resolution_sla, acc["resolution_sla_evaluated"]),
        ("response_efficiency", "首次响应速度", response_efficiency, len(acc["response_efficiency_scores"])),
        ("resolution_efficiency", "首次解决速度", resolution_efficiency, len(acc["resolution_efficiency_scores"])),
        ("workload", "团队相对工作量", workload, resolved_count),
    ]

    sample_count = acc["response_sla_evaluated"] + acc["resolution_sla_evaluated"]
    available_weight = sum(
        SCORE_COMPONENT_WEIGHTS[key]
        for key, _label, score, _count in definitions
        if score is not None
    )
    # Workload alone must never create an apparently meaningful overall score.
    has_sla_sample = sample_count > 0
    weighted_total = sum(
        score * SCORE_COMPONENT_WEIGHTS[key]
        for key, _label, score, _count in definitions
        if score is not None
    )
    total_score = (
        round(weighted_total / available_weight, 2)
        if has_sla_sample and available_weight > 0 else None
    )

    components = [
        AgentPerformanceScoreComponent(
            key=key,
            label=label,
            weight_percent=SCORE_COMPONENT_WEIGHTS[key],
            score_percent=score,
            contribution_points=(
                round(score * SCORE_COMPONENT_WEIGHTS[key] / available_weight, 2)
                if score is not None and available_weight > 0 else None
            ),
            sample_count=count,
        )
        for key, label, score, count in definitions
    ]

    status = "NO_DATA" if not has_sla_sample else (
        "PROVISIONAL" if sample_count < 5 else "READY"
    )
    return AgentPerformanceScore(
        total_score=total_score,
        grade=_score_grade(total_score),
        status=status,
        sample_count=sample_count,
        components=components,
    )


def _score_summary(items: list[AgentPerformanceItem]) -> AgentPerformanceScoreSummary:
    scored = [item for item in items if item.score.total_score is not None]
    if not scored:
        return AgentPerformanceScoreSummary(scored_agent_count=0)

    top = max(
        scored,
        key=lambda item: (
            item.score.total_score or 0,
            item.metrics.first_resolved_tickets,
            item.metrics.assigned_tickets,
            -item.agent_id,
        ),
    )
    average = sum(item.score.total_score or 0 for item in scored) / len(scored)
    return AgentPerformanceScoreSummary(
        average_score=round(average, 2),
        top_score=top.score.total_score,
        top_agent_id=top.agent_id,
        top_agent_name=top.display_name,
        scored_agent_count=len(scored),
    )


def _summary_from_accumulators(
    accumulators: dict[int, dict[str, Any]],
) -> AgentPerformanceSummary:
    total = _new_accumulator()
    for agent_id, acc in accumulators.items():
        # Count an assignment once per Agent-ticket pair, including when a
        # ticket was reassigned to another Agent during the same period.
        total["assigned_ticket_ids"].update(
            (agent_id, ticket_id) for ticket_id in acc["assigned_ticket_ids"]
        )
        total["active_tickets"] += acc["active_tickets"]
        total["response_durations_minutes"].extend(acc["response_durations_minutes"])
        total["first_resolved_durations_hours"].extend(acc["first_resolved_durations_hours"])
        total["response_sla_evaluated"] += acc["response_sla_evaluated"]
        total["response_sla_met"] += acc["response_sla_met"]
        total["resolution_sla_evaluated"] += acc["resolution_sla_evaluated"]
        total["resolution_sla_met"] += acc["resolution_sla_met"]
        total["response_efficiency_scores"].extend(acc["response_efficiency_scores"])
        total["resolution_efficiency_scores"].extend(acc["resolution_efficiency_scores"])

    metrics = _metrics_from_accumulator(total)
    return AgentPerformanceSummary(
        **metrics.model_dump(),
        agent_count=len(accumulators),
    )


def _build_agent_performance(
    db: Session,
    period: AgentPerformancePeriod,
    agents: list[tuple[int, str]],
) -> tuple[datetime, datetime, dict[int, dict[str, Any]]]:
    start_at, end_at = _period_bounds(period)
    start_naive = _utc_naive(start_at)
    end_naive = _utc_naive(end_at)
    agent_ids = {agent_id for agent_id, _ in agents}
    accumulators = {agent_id: _new_accumulator() for agent_id in agent_ids}

    if not agent_ids:
        return start_at, end_at, accumulators

    # Current active workload is a snapshot, not a period event count.
    active_rows = db.execute(
        select(Ticket.assignee_id, func.count(Ticket.id))
        .where(
            Ticket.deleted_at.is_(None),
            Ticket.assignee_id.in_(agent_ids),
            Ticket.status.in_(("ASSIGNED", "IN_PROGRESS")),
        )
        .group_by(Ticket.assignee_id)
    ).all()
    for agent_id, count in active_rows:
        accumulators[int(agent_id)]["active_tickets"] = int(count or 0)

    # Count distinct tickets assigned to each Agent within the selected window.
    assignment_rows = db.execute(
        select(TicketHistory.ticket_id, TicketHistory.new_value)
        .join(Ticket, Ticket.id == TicketHistory.ticket_id)
        .where(
            Ticket.deleted_at.is_(None),
            TicketHistory.action_type == "ASSIGN",
            TicketHistory.field_name == "assignee_id",
            TicketHistory.created_at >= start_naive,
            TicketHistory.created_at < end_naive,
        )
    ).all()
    for ticket_id, new_value in assignment_rows:
        agent_id = _to_int(new_value)
        if agent_id in accumulators:
            accumulators[agent_id]["assigned_ticket_ids"].add(int(ticket_id))

    # Find the first Agent-authored comment per ticket. This matches the
    # first-response definition used by the existing SLA overview.
    first_response_at = (
        select(
            TicketComment.ticket_id.label("ticket_id"),
            func.min(TicketComment.created_at).label("first_at"),
        )
        .join(Ticket, Ticket.id == TicketComment.ticket_id)
        .join(User, User.id == TicketComment.user_id)
        .join(Role, Role.id == User.role_id)
        .where(
            Ticket.deleted_at.is_(None),
            Role.code == "AGENT",
        )
        .group_by(TicketComment.ticket_id)
        .subquery()
    )
    first_response_id = (
        select(
            TicketComment.ticket_id.label("ticket_id"),
            func.min(TicketComment.id).label("comment_id"),
        )
        .join(
            first_response_at,
            and_(
                first_response_at.c.ticket_id == TicketComment.ticket_id,
                first_response_at.c.first_at == TicketComment.created_at,
            ),
        )
        .group_by(TicketComment.ticket_id)
        .subquery()
    )
    response_rows = db.execute(
        select(
            TicketComment.user_id,
            Ticket.created_at,
            Ticket.priority,
            TicketComment.created_at.label("response_at"),
        )
        .join(Ticket, Ticket.id == TicketComment.ticket_id)
        .join(first_response_id, first_response_id.c.comment_id == TicketComment.id)
        .where(
            Ticket.deleted_at.is_(None),
            TicketComment.created_at >= start_naive,
            TicketComment.created_at < end_naive,
        )
    ).all()

    policies = {
        row.priority: {
            "first_response_hours": int(row.first_response_hours),
            "resolution_hours": int(row.resolution_hours),
        }
        for row in db.execute(
            select(
                SLAPolicy.priority,
                SLAPolicy.first_response_hours,
                SLAPolicy.resolution_hours,
            ).where(
                SLAPolicy.enabled.is_(True),
                SLAPolicy.first_response_hours.is_not(None),
                SLAPolicy.resolution_hours.is_not(None),
            )
        )
    }

    for row in response_rows:
        agent_id = int(row.user_id)
        if agent_id not in accumulators:
            continue
        created_at = _utc_naive(row.created_at)
        response_at = _utc_naive(row.response_at)
        elapsed_minutes = (response_at - created_at).total_seconds() / 60
        if elapsed_minutes < 0:
            continue

        acc = accumulators[agent_id]
        acc["response_durations_minutes"].append(elapsed_minutes)
        policy = policies.get(row.priority)
        if policy is not None:
            target_minutes = policy["first_response_hours"] * 60
            acc["response_sla_evaluated"] += 1
            if elapsed_minutes <= target_minutes:
                acc["response_sla_met"] += 1
            speed_score = 100.0 if elapsed_minutes <= 0 else min(
                100.0, target_minutes / elapsed_minutes * 100
            )
            acc["response_efficiency_scores"].append(speed_score)

    # Resolve each ticket's first-ever transition to RESOLVED, not every
    # re-open/re-resolve cycle. The operator owns the first-resolution result.
    first_resolution_at = (
        select(
            TicketHistory.ticket_id.label("ticket_id"),
            func.min(TicketHistory.created_at).label("first_at"),
        )
        .join(Ticket, Ticket.id == TicketHistory.ticket_id)
        .where(
            Ticket.deleted_at.is_(None),
            TicketHistory.action_type == "STATUS_CHANGE",
            TicketHistory.field_name == "status",
            func.json_unquote(TicketHistory.new_value) == "RESOLVED",
        )
        .group_by(TicketHistory.ticket_id)
        .subquery()
    )
    first_resolution_id = (
        select(
            TicketHistory.ticket_id.label("ticket_id"),
            func.min(TicketHistory.id).label("history_id"),
        )
        .join(
            first_resolution_at,
            and_(
                first_resolution_at.c.ticket_id == TicketHistory.ticket_id,
                first_resolution_at.c.first_at == TicketHistory.created_at,
            ),
        )
        .group_by(TicketHistory.ticket_id)
        .subquery()
    )
    resolution_rows = db.execute(
        select(
            TicketHistory.operator_id,
            Ticket.created_at,
            Ticket.priority,
            TicketHistory.created_at.label("resolved_at"),
        )
        .join(Ticket, Ticket.id == TicketHistory.ticket_id)
        .join(first_resolution_id, first_resolution_id.c.history_id == TicketHistory.id)
        .where(
            Ticket.deleted_at.is_(None),
            TicketHistory.created_at >= start_naive,
            TicketHistory.created_at < end_naive,
        )
    ).all()

    for row in resolution_rows:
        agent_id = int(row.operator_id)
        if agent_id not in accumulators:
            continue
        created_at = _utc_naive(row.created_at)
        resolved_at = _utc_naive(row.resolved_at)
        elapsed_hours = (resolved_at - created_at).total_seconds() / 3600
        if elapsed_hours < 0:
            continue

        acc = accumulators[agent_id]
        acc["first_resolved_durations_hours"].append(elapsed_hours)
        policy = policies.get(row.priority)
        if policy is not None:
            target_hours = policy["resolution_hours"]
            acc["resolution_sla_evaluated"] += 1
            if elapsed_hours <= target_hours:
                acc["resolution_sla_met"] += 1
            speed_score = 100.0 if elapsed_hours <= 0 else min(
                100.0, target_hours / elapsed_hours * 100
            )
            acc["resolution_efficiency_scores"].append(speed_score)

    return start_at, end_at, accumulators


def get_agent_performance_overview(
    db: Session,
    period: AgentPerformancePeriod,
) -> AgentPerformanceOverviewResponse:
    agents = [
        (int(row.id), row.display_name)
        for row in db.execute(
            select(User.id, User.display_name)
            .join(Role, Role.id == User.role_id)
            .where(Role.code == "AGENT")
            .order_by(User.display_name.asc(), User.id.asc())
        )
    ]
    start_at, end_at, accumulators = _build_agent_performance(db, period, agents)

    team_max_resolved = max(
        (len(acc["first_resolved_durations_hours"]) for acc in accumulators.values()),
        default=0,
    )
    items = [
        AgentPerformanceItem(
            agent_id=agent_id,
            display_name=display_name,
            metrics=_metrics_from_accumulator(accumulators[agent_id]),
            score=_score_from_accumulator(accumulators[agent_id], team_max_resolved),
        )
        for agent_id, display_name in agents
    ]
    items.sort(
        key=lambda item: (
            item.score.total_score is None,
            -(item.score.total_score or 0),
            -item.metrics.first_resolved_tickets,
            -item.metrics.assigned_tickets,
            item.display_name.casefold(),
            item.agent_id,
        )
    )

    return AgentPerformanceOverviewResponse(
        period=period,
        start_at=start_at,
        end_at=end_at,
        summary=_summary_from_accumulators(accumulators),
        score_summary=_score_summary(items),
        agents=items,
    )


def get_my_agent_performance(
    db: Session,
    current_user: User,
    period: AgentPerformancePeriod,
) -> MyAgentPerformanceResponse:
    role_code = (
        current_user.role.code.strip().upper()
        if current_user.role is not None and isinstance(current_user.role.code, str)
        else None
    )
    if role_code != "AGENT":
        raise UnsupportedAgentPerformanceRoleError("Only AGENT can access personal performance")

    agents = [
        (int(row.id), row.display_name)
        for row in db.execute(
            select(User.id, User.display_name)
            .join(Role, Role.id == User.role_id)
            .where(Role.code == "AGENT")
            .order_by(User.display_name.asc(), User.id.asc())
        )
    ]
    if all(agent_id != int(current_user.id) for agent_id, _name in agents):
        agents.append((int(current_user.id), current_user.display_name))

    start_at, end_at, accumulators = _build_agent_performance(db, period, agents)
    team_max_resolved = max(
        (len(acc["first_resolved_durations_hours"]) for acc in accumulators.values()),
        default=0,
    )
    current_accumulator = accumulators[int(current_user.id)]

    return MyAgentPerformanceResponse(
        period=period,
        start_at=start_at,
        end_at=end_at,
        agent=AgentPerformanceItem(
            agent_id=int(current_user.id),
            display_name=current_user.display_name,
            metrics=_metrics_from_accumulator(current_accumulator),
            score=_score_from_accumulator(current_accumulator, team_max_resolved),
        ),
    )
