"""批量操作共用一个事务，锁定并验证整批后才写入。"""
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Role, Ticket, User
from app.schemas.ticket_batch import BatchAssign, BatchPriority, BatchReceipt
from app.schemas.ticket_staff import PriorityChange
from app.services.ticket_service import apply_assignment
from app.services.ticket_staff import ACTIVE, apply_staff_action


def change_batch(db: Session, actor: User, data: BatchAssign | BatchPriority,
                 metadata: tuple[str | None, str | None]) -> BatchReceipt:
    try:
        if actor.role.code != "ADMIN":
            raise HTTPException(403, "仅管理员可执行批量操作。")

        expected = {item.ticket_id: item for item in data.items}
        tickets = db.scalars(
            select(Ticket).where(Ticket.id.in_(sorted(expected)), Ticket.deleted_at.is_(None))
            .order_by(Ticket.id).with_for_update().execution_options(populate_existing=True)
        ).all()
        if len(tickets) != len(expected):
            raise HTTPException(409, "部分工单已不存在，本批未修改。")
        for ticket in tickets:
            item = expected[ticket.id]
            if (ticket.status not in ACTIVE or ticket.status != item.expected_status
                    or ticket.assignee_id != item.expected_assignee_id
                    or ticket.priority != item.expected_priority):
                raise HTTPException(409, f"{ticket.ticket_no} 已变化或不可操作，本批未修改。")
            if isinstance(data, BatchAssign):
                if ticket.status != "OPEN" or ticket.assignee_id is not None:
                    raise HTTPException(409, f"{ticket.ticket_no} 不可首次分配，本批未修改。")
            elif ticket.priority == data.priority:
                raise HTTPException(422, f"{ticket.ticket_no} 已是目标优先级，请取消勾选。")

        batch_id = uuid4().hex
        if isinstance(data, BatchAssign):
            agent = db.scalar(
                select(User).join(Role, Role.id == User.role_id)
                .where(User.id == data.assignee_id, User.is_active.is_(True), Role.code == "AGENT")
                .with_for_update(read=True).execution_options(populate_existing=True)
            )
            if agent is None:
                raise HTTPException(409, "所选处理人员不可用，本批未修改。")
            for ticket in tickets:
                apply_assignment(db, ticket, agent, actor)
                db.add(AuditLog(
                    actor_user_id=actor.id, actor_username=actor.username, actor_role=actor.role.code,
                    action="ticket.assigned", resource_type="ticket", resource_id=str(ticket.id),
                    description=f"批量分配工单负责人 · {ticket.ticket_no}",
                    details={"assignee_id": agent.id, "batch_id": batch_id},
                    ip_address=metadata[0], user_agent=metadata[1],
                ))
        else:
            for ticket in tickets:
                change = PriorityChange(**expected[ticket.id].model_dump(exclude={"ticket_id"}),
                                        priority=data.priority, reason=data.reason)
                apply_staff_action(db, ticket, actor, change, metadata, batch_id=batch_id)

        result = BatchReceipt(batch_id=batch_id, count=len(tickets))
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
