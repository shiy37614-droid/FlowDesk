"""Read-only guidance cohort details. Keep the cockpit's time-window semantics."""
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Category, GuidanceProposal, Ticket, User
from app.schemas.ai_guidance_details import (
    AIGuidanceDetailList,
    AIGuidanceDetailRead,
    GuidanceOutcome,
    GuidanceValues,
)
from app.services import ai_cockpit_service as cockpit


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _safe_values(raw: object) -> GuidanceValues | None:
    """Only expose the supported historical category and priority fields."""
    if not isinstance(raw, dict):
        return None
    values: GuidanceValues = {}
    category_id = raw.get("category_id")
    if type(category_id) is int and category_id > 0:
        values["category_id"] = category_id

    priority = raw.get("priority")
    if isinstance(priority, str) and priority in ("LOW", "NORMAL", "HIGH"):
        values["priority"] = priority
    return values or None


def _category_id(values: GuidanceValues | None) -> int | None:
    if values is None:
        return None
    value = values.get("category_id")
    return value if type(value) is int else None


def get_guidance_details(
    db: Session,
    period: str,
    outcome: GuidanceOutcome | None = None,
    page: int = 1,
    page_size: int = 10,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> AIGuidanceDetailList:
    # Use the same UTC cohort as the cockpit summary.
    end = _utc_naive(end_at) if end_at is not None else cockpit._utc_now_naive()
    start = _utc_naive(start_at) if start_at is not None else cockpit._period_start(period, end)
    if start > end:
        raise ValueError("开始时间不能晚于结束时间")

    conditions = [
        GuidanceProposal.created_at >= start,
        GuidanceProposal.created_at <= end,
    ]

    # Count only adoptions that were observed by the report cutoff.
    if outcome == "adopted":
        conditions.append(GuidanceProposal.adopted_at <= end)
    elif outcome == "unadopted":
        conditions.append(or_(
            GuidanceProposal.adopted_at.is_(None),
            GuidanceProposal.adopted_at > end,
        ))

    total = int(db.scalar(
        select(func.count()).select_from(GuidanceProposal).where(*conditions)
    ) or 0)

    # The digest is used only as a stable ordering tie-breaker, not returned.
    proposals = list(db.scalars(
        select(GuidanceProposal)
        .where(*conditions)
        .order_by(GuidanceProposal.created_at.desc(), GuidanceProposal.proposal_digest.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ))

    # Build lookups for this page, not one query for every proposal.
    ticket_ids = {p.ticket_id for p in proposals if p.ticket_id is not None}
    ticket_map = {}
    if ticket_ids:
        ticket_map = {
            row.id: row
            for row in db.execute(
                select(Ticket.id, Ticket.ticket_no, Ticket.title)
                .where(Ticket.id.in_(ticket_ids), Ticket.deleted_at.is_(None))
            )
        }

    snapshots = [
        (_safe_values(p.previous_values), _safe_values(p.suggested_changes))
        for p in proposals
    ]
    category_ids = {
        category_id
        for snapshot in snapshots
        for values in snapshot
        if (category_id := _category_id(values)) is not None
    }
    category_names = {}
    if category_ids:
        category_names = dict(db.execute(
            select(Category.id, Category.name).where(Category.id.in_(category_ids))
        ).all())

    user_ids = set()
    for p in proposals:
        if p.generated_by_id is not None:
            user_ids.add(p.generated_by_id)
        if p.adopted_at is not None and p.adopted_at <= end and p.adopted_by_id is not None:
            user_ids.add(p.adopted_by_id)

    user_names = {}
    if user_ids:
        user_names = dict(db.execute(
            select(User.id, User.display_name).where(User.id.in_(user_ids))
        ).all())

    items = []
    for p, (previous, suggested) in zip(proposals, snapshots):
        ticket = ticket_map.get(p.ticket_id)
        adopted = p.adopted_at is not None and p.adopted_at <= end
        adopter_id = p.adopted_by_id if adopted else None

        if adopted:
            expired = False
        elif p.expires_at is None:
            expired = None
        else:
            expired = p.expires_at <= end

        items.append(AIGuidanceDetailRead(
            ticket_id=p.ticket_id,
            ticket_no=ticket.ticket_no if ticket is not None else None,
            ticket_title=ticket.title if ticket is not None else None,
            generated_by_id=p.generated_by_id,
            generated_by_name=user_names.get(p.generated_by_id),
            previous_values=previous,
            suggested_changes=suggested,
            previous_category_name=category_names.get(_category_id(previous)),
            suggested_category_name=category_names.get(_category_id(suggested)),
            created_at=p.created_at,
            expires_at=p.expires_at,
            adopted_at=p.adopted_at if adopted else None,
            adopted_by_id=adopter_id,
            adopted_by_name=user_names.get(adopter_id),
            outcome="adopted" if adopted else "unadopted",
            expired=expired,
            legacy=p.ticket_id is None,
        ))

    return AIGuidanceDetailList(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size,
        start_at=start,
        end_at=end,
    )
