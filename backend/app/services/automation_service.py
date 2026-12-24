from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import AutomationRule, Notification, Ticket, TicketHistory, User

RANK = {"LOW": 1, "NORMAL": 2, "HIGH": 3}

def list_rules(db: Session):
    return list(db.scalars(select(AutomationRule).order_by(AutomationRule.priority.asc(), AutomationRule.id.asc())).all())

def apply_creation_rules(db: Session, ticket: Ticket) -> list[int]:
    """Run enabled TICKET_CREATED rules in the ticket's creation transaction."""
    rules = db.scalars(select(AutomationRule).where(AutomationRule.is_enabled.is_(True), AutomationRule.trigger_event == "TICKET_CREATED").order_by(AutomationRule.priority.asc(), AutomationRule.id.asc())).all()
    executed = []
    smart = None
    for rule in rules:
        conditions = rule.conditions or {}
        if conditions.get("category_id") is not None and conditions["category_id"] != ticket.category_id:
            continue
        if conditions.get("priority") is not None and conditions["priority"] != ticket.priority:
            continue
        if rule.action_type == "SET_PRIORITY" and rule.action_value in RANK and RANK[rule.action_value] > RANK.get(ticket.priority, 0):
            old = ticket.priority
            ticket.priority = rule.action_value
            db.add(TicketHistory(ticket_id=ticket.id, operator_id=ticket.creator_id, action_type="FIELD_UPDATE", field_name="priority", old_value=old, new_value=rule.action_value))
        elif rule.action_type == "NOTIFY_ADMIN":
            if conditions.get("strategy"):
                if smart is None:
                    smart = rule
                continue
            admins = db.scalars(select(User).where(User.role.has(code="ADMIN"), User.is_active.is_(True))).all()
            for admin in admins:
                db.add(Notification(user_id=admin.id, ticket_id=ticket.id, notification_type="AUTOMATION", title="自动化规则提醒", message=f"规则「{rule.name}」匹配了新工单 {ticket.ticket_no}：{ticket.title}", event_key=f"automation:{rule.id}:ticket:{ticket.id}", link_url=f"/tickets/{ticket.id}"))
        else:
            continue
        executed.append(rule.id)
    if smart and ticket.status == "OPEN" and ticket.assignee_id is None:
        from app.services.smart_routing import execute
        label = execute(db, ticket, smart)
        for admin in db.scalars(select(User).where(User.role.has(code="ADMIN"), User.is_active.is_(True))):
            db.add(Notification(user_id=admin.id, ticket_id=ticket.id, notification_type="AUTOMATION",
                title="智能分流提醒", message=f"{ticket.ticket_no} · {label}",
                event_key=f"automation:{smart.id}:ticket:{ticket.id}", link_url=f"/tickets/{ticket.id}"))
        executed.append(smart.id)
    return executed
