"""Local routing for new tickets. Planning never writes to the database."""
from sqlalchemy import select

from app.models import AuditLog, Category, Notification, Role, TicketHistory, User
from app.services.ai_assistant_service import _category_score, _normalise, _priority
from app.services.email_outbox_service import queue_ticket_event_email


def plan(db, title, description, category_id, priority, strategy):
    from app.services.ai_agent_service import ranked_agents
    text = _normalise(title + " " + description)
    ranked = sorted((( _category_score(c, text), c.id, c.name)
                     for c in db.scalars(select(Category))), key=lambda x: (-x[0], x[1]))
    score, target, name = ranked[0] if ranked else (0, None, None)
    gap = score - (ranked[1][0] if len(ranked) > 1 else 0)
    clear = score >= 2 and gap >= 2
    risk = priority == "HIGH" or _priority(text)[0] == "HIGH" or any(
        term in text for term in ("泄露", "勒索", "入侵", "被盗", "误删", "全员", "宕机", "数据库损坏"))
    agent = None
    if risk:
        reason = "高风险，保留原分类并由管理员核查"
    elif not clear:
        reason = "分类依据不足或多个分类接近，转人工判断"
    elif strategy == "CLASSIFY":
        reason = "按推荐分类处理，等待人工分派"
    else:
        people = ranked_agents(db, target)
        agent = people[0] if people else None
        reason = ("按在办量和同类经验推荐" if strategy == "SUGGEST" else "自动分类并分派") if agent else "暂无可用处理人，保留原分类并转人工"
    return dict(risk=risk, category=name if clear else None, category_id=target if clear else None,
                candidate=agent, reason=reason, strategy=strategy,
                apply=bool(not risk and clear and (strategy == "CLASSIFY" or (strategy == "AUTO" and agent))))


def execute(db, ticket, rule):
    strategy = rule.conditions["strategy"]
    decision = plan(db, ticket.title, ticket.description, ticket.category_id, ticket.priority, strategy)
    agent = decision["candidate"]
    recipient = None
    if decision["apply"] and agent:
        recipient = db.scalar(select(User).join(User.role).where(
            User.id == agent["id"], User.is_active.is_(True), Role.code == "AGENT"
        ).with_for_update().execution_options(populate_existing=True))
        if recipient is None:
            decision.update(apply=False, reason="候选人已不可用，请人工分派")
    changes = {}
    if decision["apply"]:
        changes["category_id"] = decision["category_id"]
        if recipient:
            changes.update(assignee_id=recipient.id, status="ASSIGNED")
    for field, value in changes.items():
        old = getattr(ticket, field)
        if old != value:
            db.add(TicketHistory(ticket_id=ticket.id, operator_id=rule.created_by,
                                 action_type="ASSIGN" if field != "category_id" else "UPDATE",
                                 field_name=field, old_value=old, new_value=value))
            setattr(ticket, field, value)
    if recipient:
        for user in ([recipient] if recipient.id == ticket.creator_id else [recipient, ticket.creator]):
            queue_ticket_event_email(db, recipient=user, ticket_id=ticket.id, ticket_no=ticket.ticket_no,
                event_key=f"ticket:{ticket.id}:assigned:{recipient.id}", subject="工单自动分派",
                message=f"工单 {ticket.ticket_no} 已由系统分派给 {recipient.display_name}。")
        db.add(Notification(user_id=recipient.id, ticket_id=ticket.id, notification_type="AUTOMATION",
                            event_key=f"routing:{ticket.id}:assigned", title="收到自动分派工单",
                            message=f"请处理工单 {ticket.ticket_no}", link_url=f"/tickets/{ticket.id}"))
    label = decision["reason"]
    if decision["category"]:
        label += " · 建议分类 " + decision["category"]
    if agent:
        label += f" · {agent['name']}（在办 {agent['active']}，同类已解决 {agent['similar']}）"
    db.add(AuditLog(action="automation.routed", actor_role="SYSTEM", actor_username="FlowDesk",
                    resource_type="ticket", resource_id=str(ticket.id), description=label[:255],
                    details=dict(rule_id=rule.id, strategy=strategy, risk=decision["risk"],
                                 recommended_category=decision["category_id"], changes=changes)))
    return label
