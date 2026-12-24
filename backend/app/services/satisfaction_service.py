from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.models import Ticket, TicketSatisfaction, User
from app.schemas.satisfaction import SatisfactionCreate


class SatisfactionNotFoundError(Exception):
    pass


class SatisfactionTicketNotEligibleError(Exception):
    pass


class SatisfactionAlreadySubmittedError(Exception):
    pass


class SatisfactionForbiddenError(Exception):
    pass


ELIGIBLE_TICKET_STATUSES = {"RESOLVED", "CLOSED"}


def _role_code(user: User) -> str | None:
    role = getattr(user, "role", None)
    code = getattr(role, "code", None)
    return code.strip().upper() if isinstance(code, str) else None


def submit_ticket_satisfaction(
    db: Session,
    *,
    ticket_id: int,
    current_user: User,
    data: SatisfactionCreate,
) -> TicketSatisfaction:
    """Create one immutable rating, locking the ticket to avoid concurrent duplicates."""
    if _role_code(current_user) != "USER":
        raise SatisfactionForbiddenError("Only ticket creators can submit customer satisfaction")

    ticket = db.scalar(
        select(Ticket)
        .where(Ticket.id == ticket_id, Ticket.deleted_at.is_(None))
        .with_for_update()
    )
    if ticket is None:
        raise SatisfactionNotFoundError("Ticket not found")
    if ticket.creator_id != current_user.id:
        raise SatisfactionForbiddenError("Only the ticket creator can rate this ticket")
    if ticket.status not in ELIGIBLE_TICKET_STATUSES:
        raise SatisfactionTicketNotEligibleError("Only resolved or closed tickets can be rated")

    existing = db.scalar(
        select(TicketSatisfaction).where(TicketSatisfaction.ticket_id == ticket_id).with_for_update()
    )
    if existing is not None:
        raise SatisfactionAlreadySubmittedError("This ticket has already been rated")

    record = TicketSatisfaction(
        ticket_id=ticket.id,
        customer_id=current_user.id,
        agent_id=ticket.assignee_id,
        rating=data.rating,
        feedback=data.feedback,
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except IntegrityError as exc:
        db.rollback()
        raise SatisfactionAlreadySubmittedError("This ticket has already been rated") from exc
    except Exception:
        db.rollback()
        raise


def get_ticket_satisfaction(
    db: Session,
    *,
    ticket_id: int,
    current_user: User,
) -> TicketSatisfaction | None:
    ticket = db.scalar(
        select(Ticket).where(Ticket.id == ticket_id, Ticket.deleted_at.is_(None))
    )
    if ticket is None:
        raise SatisfactionNotFoundError("Ticket not found")

    role_code = _role_code(current_user)
    allowed = (
        role_code == "ADMIN"
        or (role_code == "AGENT" and ticket.assignee_id == current_user.id)
        or (role_code == "USER" and ticket.creator_id == current_user.id)
    )
    if not allowed:
        # Use 404 semantics at the API boundary to avoid disclosing ticket existence.
        raise SatisfactionNotFoundError("Ticket not found")

    return db.scalar(
        select(TicketSatisfaction).where(TicketSatisfaction.ticket_id == ticket_id)
    )


def _date_conditions(
    start_at: datetime | None,
    end_at: datetime | None,
) -> list[Any]:
    conditions: list[Any] = []
    if start_at is not None:
        conditions.append(TicketSatisfaction.created_at >= start_at)
    if end_at is not None:
        conditions.append(TicketSatisfaction.created_at <= end_at)
    return conditions


def get_satisfaction_summary(
    db: Session,
    *,
    agent_id: int | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    include_rankings: bool = False,
) -> dict[str, Any]:
    conditions = _date_conditions(start_at, end_at)
    if agent_id is not None:
        conditions.append(TicketSatisfaction.agent_id == agent_id)

    aggregate = db.execute(
        select(
            func.count(TicketSatisfaction.id),
            func.avg(TicketSatisfaction.rating),
            func.sum(case((TicketSatisfaction.rating >= 4, 1), else_=0)),
        ).where(*conditions)
    ).one()
    total = int(aggregate[0] or 0)
    average = float(aggregate[1]) if aggregate[1] is not None else None
    positive = int(aggregate[2] or 0)

    distribution_rows = db.execute(
        select(TicketSatisfaction.rating, func.count(TicketSatisfaction.id))
        .where(*conditions)
        .group_by(TicketSatisfaction.rating)
    ).all()
    distribution_map = {int(row[0]): int(row[1]) for row in distribution_rows}

    result: dict[str, Any] = {
        "total_ratings": total,
        "average_rating": round(average, 2) if average is not None else None,
        "positive_rate_percent": round(positive * 100 / total, 2) if total else 0.0,
        "rating_distribution": [
            {"rating": rating, "count": distribution_map.get(rating, 0)}
            for rating in range(1, 6)
        ],
        "agent_rankings": [],
    }

    if include_rankings:
        Agent = aliased(User)
        ranking_rows = db.execute(
            select(
                TicketSatisfaction.agent_id,
                Agent.display_name,
                func.count(TicketSatisfaction.id),
                func.avg(TicketSatisfaction.rating),
                func.sum(case((TicketSatisfaction.rating >= 4, 1), else_=0)),
            )
            .join(Agent, Agent.id == TicketSatisfaction.agent_id)
            .where(*_date_conditions(start_at, end_at), TicketSatisfaction.agent_id.is_not(None))
            .group_by(TicketSatisfaction.agent_id, Agent.display_name)
            .order_by(func.avg(TicketSatisfaction.rating).desc(), func.count(TicketSatisfaction.id).desc())
        ).all()
        result["agent_rankings"] = [
            {
                "agent_id": int(row[0]),
                "display_name": row[1],
                "total_ratings": int(row[2]),
                "average_rating": round(float(row[3]), 2),
                "positive_rate_percent": round(int(row[4] or 0) * 100 / int(row[2]), 2),
            }
            for row in ranking_rows
        ]

    return result


def list_satisfaction_records(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    rating: int | None = None,
    agent_id: int | None = None,
    keyword: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    Agent = aliased(User)
    conditions = _date_conditions(start_at, end_at)
    if rating is not None:
        conditions.append(TicketSatisfaction.rating == rating)
    if agent_id is not None:
        conditions.append(TicketSatisfaction.agent_id == agent_id)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        conditions.append(or_(
            Ticket.ticket_no.ilike(pattern),
            Ticket.title.ilike(pattern),
            User.display_name.ilike(pattern),
            User.username.ilike(pattern),
            TicketSatisfaction.feedback.ilike(pattern),
        ))

    count_statement = select(func.count(TicketSatisfaction.id)).join(
        Ticket, Ticket.id == TicketSatisfaction.ticket_id
    ).join(User, User.id == TicketSatisfaction.customer_id)
    statement = (
        select(TicketSatisfaction, Ticket.ticket_no, User.display_name, Agent.display_name)
        .join(Ticket, Ticket.id == TicketSatisfaction.ticket_id)
        .join(User, User.id == TicketSatisfaction.customer_id)
        .outerjoin(Agent, Agent.id == TicketSatisfaction.agent_id)
    )
    if conditions:
        count_statement = count_statement.where(*conditions)
        statement = statement.where(*conditions)

    total = int(db.scalar(count_statement) or 0)
    statement = statement.order_by(TicketSatisfaction.created_at.desc(), TicketSatisfaction.id.desc())
    if limit is not None:
        statement = statement.limit(limit)
    else:
        statement = statement.offset((page - 1) * page_size).limit(page_size)

    rows = db.execute(statement).all()
    items = [
        {
            "id": row[0].id,
            "ticket_id": row[0].ticket_id,
            "ticket_no": row[1],
            "customer_id": row[0].customer_id,
            "customer_display_name": row[2],
            "agent_id": row[0].agent_id,
            "agent_display_name": row[3],
            "rating": row[0].rating,
            "feedback": row[0].feedback,
            "created_at": row[0].created_at,
        }
        for row in rows
    ]
    return items, total
