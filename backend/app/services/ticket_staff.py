"""Staff-only notes and manual priority changes. No note body enters public records."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Notification, Role, Ticket, TicketHistory, TicketStaffNote, User
from app.schemas.ticket import TicketRead
from app.schemas.ticket_staff import NoteCreate, NotePage, NoteRead, PriorityChange

ACTIVE = ("OPEN", "ASSIGNED", "IN_PROGRESS")
LABEL = {"LOW": "低", "NORMAL": "普通", "HIGH": "高"}
PAGE_SIZE = 10


def _staff_ticket(db: Session, ticket_id: int, actor: User, *, write: bool) -> Ticket:
    query = select(Ticket).where(Ticket.id == ticket_id, Ticket.deleted_at.is_(None))
    if actor.role.code == "AGENT":
        query = query.where(Ticket.assignee_id == actor.id)
    elif actor.role.code != "ADMIN":
        raise HTTPException(403, "仅限管理员和当前负责人。")
    # Locking reads also see a transfer committed after authentication.
    ticket = db.scalar(query.with_for_update(read=not write).execution_options(populate_existing=True))
    if ticket is None:
        raise HTTPException(404, "工单不存在或已无权查看。")
    return ticket


def list_notes(db: Session, ticket_id: int, actor: User, before: int | None) -> NotePage:
    _staff_ticket(db, ticket_id, actor, write=False)
    query = (select(TicketStaffNote, User.display_name, User.username)
             .join(User, User.id == TicketStaffNote.author_id)
             .where(TicketStaffNote.ticket_id == ticket_id))
    if before is not None:
        query = query.where(TicketStaffNote.id < before)
    rows = db.execute(query.order_by(TicketStaffNote.id.desc()).limit(PAGE_SIZE + 1)).all()
    items = [NoteRead(id=n.id, author_id=n.author_id, author=name or username, content=n.content,
                      old_priority=n.old_priority, new_priority=n.new_priority, created_at=n.created_at)
             for n, name, username in rows[:PAGE_SIZE]]
    return NotePage(items=items, next_before=items[-1].id if len(rows) > PAGE_SIZE else None)


def _recipients(db: Session, ticket: Ticket, actor: User):
    query = select(User.id).join(Role, Role.id == User.role_id).where(
        User.is_active.is_(True), User.id != actor.id)
    if actor.role.code == "ADMIN":
        if ticket.assignee_id is None:
            return []
        query = query.where(Role.code == "AGENT", User.id == ticket.assignee_id)
    else:
        query = query.where(Role.code == "ADMIN")
    return list(db.scalars(query.order_by(User.id).with_for_update(read=True)))


def apply_staff_action(db: Session, ticket: Ticket, actor: User, data: NoteCreate | PriorityChange,
                       metadata: tuple[str | None, str | None], *, batch_id: str | None = None) -> None:
    """在调用方的事务内对已锁定的工单写入历史、备注、通知和审计。"""
    changing = isinstance(data, PriorityChange)
    if changing and actor.role.code != "ADMIN":
        raise HTTPException(403, "仅管理员可手动调整优先级。")
    if (ticket.status not in ACTIVE or ticket.status != data.expected_status
            or ticket.assignee_id != data.expected_assignee_id):
        raise HTTPException(409, "工单状态或负责人已变化，请刷新后核对。")

    note = TicketStaffNote(ticket_id=ticket.id, author_id=actor.id)
    if isinstance(data, PriorityChange):
        if ticket.priority != data.expected_priority:
            raise HTTPException(409, "优先级已变化，请刷新后核对。")
        if data.priority == ticket.priority:
            raise HTTPException(422, "请选择不同的优先级。")
        note.old_priority, note.new_priority = ticket.priority, data.priority
        note.content = data.reason
        db.add(TicketHistory(ticket_id=ticket.id, operator_id=actor.id,
                             action_type="UPDATE", field_name="priority",
                             old_value=ticket.priority, new_value=data.priority))
        ticket.priority = data.priority
        title = "工单优先级已调整"
        message = f"优先级由「{LABEL[note.old_priority]}」调整为「{LABEL[data.priority]}」。"
    else:
        note.content = data.content
        title = "工单新增内部备注"
        message = "请在工单详情的内部协作区查看。"
    db.add(note)
    db.flush()
    recipients = _recipients(db, ticket, actor)
    for uid in recipients:
        db.add(Notification(
            user_id=uid, ticket_id=ticket.id,
            notification_type="TICKET_PRIORITY_CHANGED" if changing else "TICKET_STAFF_NOTE",
            title=title, message=f"工单 {ticket.ticket_no}，{message}",
            event_key=f"ticket:{ticket.id}:staff:{note.id}", link_url=f"/tickets/{ticket.id}",
        ))
    details = {"note_id": note.id, "recipient_count": len(recipients)}
    if batch_id:
        details["batch_id"] = batch_id
    if changing:
        details.update(old_priority=note.old_priority, new_priority=note.new_priority)
    db.add(AuditLog(
        actor_user_id=actor.id, actor_username=actor.username, actor_role=actor.role.code,
        action="ticket.priority_changed" if changing else "ticket.staff_note",
        resource_type="ticket", resource_id=str(ticket.id), description=f"{title} · {ticket.ticket_no}",
        details=details, ip_address=metadata[0], user_agent=metadata[1],
    ))


def record_staff_action(db: Session, ticket_id: int, actor: User, data: NoteCreate | PriorityChange,
                        metadata: tuple[str | None, str | None]) -> TicketRead:
    try:
        ticket = _staff_ticket(db, ticket_id, actor, write=True)
        apply_staff_action(db, ticket, actor, data, metadata)
        result = TicketRead.model_validate(ticket)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
