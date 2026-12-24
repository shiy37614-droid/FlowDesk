"""管理员转派。只变更负责人，工单状态及 SLA 起点保持不变。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Notification, Role, Ticket, TicketHistory, User
from app.schemas.ticket import TicketReassign
from app.services.ticket_service import (
    AssigneeNotAgentError,
    current_workflow_revision,
    TicketAssignmentForbiddenError,
    TicketNotAssignableError,
    TicketNotFoundError,
)


def reassign_ticket(
    db: Session, ticket_id: int, data: TicketReassign, actor: User,
    *, ip_address: str | None = None, user_agent: str | None = None,
) -> Ticket:
    try:
        if actor.role.code != "ADMIN":
            raise TicketAssignmentForbiddenError()

        # 两位管理员可能同时操作。等待行锁后，重新读取并核对确认时的负责人和状态。
        ticket = db.scalar(
            select(Ticket)
            .where(Ticket.id == ticket_id, Ticket.deleted_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if ticket is None:
            raise TicketNotFoundError()
        previous = ticket.assignee_id
        if (
            ticket.status not in ("ASSIGNED", "IN_PROGRESS")
            or ticket.status != data.expected_status
            or previous != data.expected_assignee_id
        ):
            raise TicketNotAssignableError()
        if (data.expected_workflow_revision is not None
                and current_workflow_revision(db, ticket.id) != data.expected_workflow_revision):
            raise TicketNotAssignableError()

        target = db.scalar(
            select(User.id).join(Role, Role.id == User.role_id)
            .where(User.id == data.assignee_id, User.is_active.is_(True), Role.code == "AGENT")
            .with_for_update(read=True)
        )
        if target is None or previous == target:
            raise AssigneeNotAgentError()

        ticket.assignee_id = target
        # 与首次分派共用绩效统计口径。非空旧值代表转派，不额外产生状态历史。
        history = TicketHistory(
            ticket_id=ticket.id, operator_id=actor.id, action_type="ASSIGN",
            field_name="assignee_id", old_value=previous, new_value=target,
        )
        db.add(history)
        db.flush()
        ticket.workflow_revision = str(history.id)
        db.add(Notification(
            user_id=target, ticket_id=ticket.id, notification_type="TICKET_REASSIGNED",
            title="你收到一张转派工单",
            message=f"工单 {ticket.ticket_no} 已转派给你，请查看详情并跟进。",
            event_key=f"ticket:{ticket.id}:reassigned:{history.id}",
            link_url=f"/tickets/{ticket.id}",
        ))
        # 不使用提交后的尽力审计。审计、历史和通知任意一项失败均回滚。
        db.add(AuditLog(
            actor_user_id=actor.id, actor_username=actor.username, actor_role=actor.role.code,
            action="ticket.reassigned", resource_type="ticket", resource_id=str(ticket.id),
            description=f"转派工单 {ticket.ticket_no}（#{previous} → #{target}）",
            details={
                "previous_assignee_id": previous, "assignee_id": target,
                "status": ticket.status, "reason": data.reason, "history_id": history.id,
            },
            ip_address=ip_address, user_agent=user_agent,
        ))
        db.flush()
        db.refresh(ticket)
        db.commit()
        return ticket
    except Exception:
        db.rollback()
        raise
