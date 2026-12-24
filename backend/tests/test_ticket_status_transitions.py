from types import SimpleNamespace

import pytest

import app.services.ticket_service as service
from app.models.ticket import Ticket
from app.models.ticket_history import TicketHistory


class FakeStatusDB:
    """只覆盖状态流转服务所需行为的轻量 Session 替身。"""

    def __init__(self, ticket, commit_error=None):
        self.ticket = ticket
        self.initial_status = ticket.status if ticket is not None else None
        self.commit_error = commit_error
        self.statement = None
        self.added = []
        self.flushes = 0
        self.commits = 0
        self.rollbacks = 0
        self.refreshed = []

    def scalar(self, statement):
        self.statement = statement
        if statement.column_descriptions[0]["entity"] is Ticket:
            return self.ticket
        return self.ticket.assignee

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        self.flushes += 1

    def commit(self):
        self.commits += 1
        if self.commit_error:
            raise self.commit_error

    def refresh(self, obj):
        self.refreshed.append(obj)

    def rollback(self):
        self.rollbacks += 1
        if self.ticket is not None:
            self.ticket.status = self.initial_status
        self.added.clear()


def make_ticket(status="RESOLVED", creator_id=5, assignee_id=9):
    return SimpleNamespace(
        id=101,
        status=status,
        creator_id=creator_id,
        assignee_id=assignee_id,
        creator=SimpleNamespace(id=creator_id, email=None),
        assignee=SimpleNamespace(id=assignee_id, email=None, is_active=True, role=SimpleNamespace(code="AGENT")) if assignee_id else None,
        title="VPN",
        ticket_no="FD-101",
        deleted_at=None,
    )


def make_user(role_code, user_id):
    return SimpleNamespace(
        id=user_id,
        username=f"user{user_id}",
        role=SimpleNamespace(code=role_code),
    )


def get_status_history(db):
    histories = [
        item for item in db.added
        if isinstance(item, TicketHistory)
    ]
    assert len(histories) == 1
    return histories[0]


def test_ticket_creator_can_reopen_resolved_ticket_and_history_is_atomic():
    ticket = make_ticket(status="RESOLVED")
    db = FakeStatusDB(ticket)
    user = make_user("USER", 5)

    result = service.transition_ticket_status(
        db=db,
        ticket_id=101,
        target_status="IN_PROGRESS",
        current_user=user,
    )

    assert result is ticket
    assert ticket.status == "IN_PROGRESS"
    # 重新打开只改变状态，不清空或更换当前负责人。
    assert ticket.assignee_id == 9
    assert db.commits == 1
    assert db.rollbacks == 0
    assert db.flushes == 2
    assert db.refreshed == [ticket]

    history = get_status_history(db)
    assert history.ticket_id == 101
    assert history.operator_id == 5
    assert history.action_type == "STATUS_CHANGE"
    assert history.field_name == "status"
    assert history.old_value == "RESOLVED"
    assert history.new_value == "IN_PROGRESS"


def test_admin_can_reopen_resolved_ticket():
    ticket = make_ticket(status="RESOLVED", creator_id=5)
    db = FakeStatusDB(ticket)

    result = service.transition_ticket_status(
        db=db,
        ticket_id=101,
        target_status="IN_PROGRESS",
        current_user=make_user("ADMIN", 1),
    )

    assert result.status == "IN_PROGRESS"
    assert db.commits == 1
    assert get_status_history(db).new_value == "IN_PROGRESS"


def test_non_creator_user_cannot_reopen_ticket():
    ticket = make_ticket(status="RESOLVED", creator_id=5)
    db = FakeStatusDB(ticket)

    with pytest.raises(service.TicketStatusTransitionForbiddenError):
        service.transition_ticket_status(
            db=db,
            ticket_id=101,
            target_status="IN_PROGRESS",
            current_user=make_user("USER", 6),
        )

    assert ticket.status == "RESOLVED"
    assert db.commits == 0
    assert db.rollbacks == 1
    assert db.added == []


def test_assigned_agent_cannot_reopen_resolved_ticket():
    ticket = make_ticket(status="RESOLVED", assignee_id=9)
    db = FakeStatusDB(ticket)

    with pytest.raises(service.TicketStatusTransitionForbiddenError):
        service.transition_ticket_status(
            db=db,
            ticket_id=101,
            target_status="IN_PROGRESS",
            current_user=make_user("AGENT", 9),
        )

    assert ticket.status == "RESOLVED"
    assert db.commits == 0
    assert db.rollbacks == 1
    assert db.added == []


def test_user_cannot_reopen_closed_ticket():
    ticket = make_ticket(status="CLOSED")
    db = FakeStatusDB(ticket)

    with pytest.raises(service.TicketStatusTransitionNotAllowedError):
        service.transition_ticket_status(
            db=db,
            ticket_id=101,
            target_status="IN_PROGRESS",
            current_user=make_user("USER", 5),
        )

    assert ticket.status == "CLOSED"
    assert db.commits == 0
    assert db.rollbacks == 1
    assert db.added == []


def test_reopening_deleted_ticket_is_not_allowed():
    db = FakeStatusDB(ticket=None)

    with pytest.raises(service.TicketNotFoundError):
        service.transition_ticket_status(
            db=db,
            ticket_id=101,
            target_status="IN_PROGRESS",
            current_user=make_user("USER", 5),
        )

    assert db.commits == 0
    assert db.rollbacks == 1

    # 查询必须排除逻辑删除工单，并使用行锁保护状态流转。
    sql = str(db.statement)
    assert "tickets.deleted_at IS NULL" in sql
    assert db.statement._for_update_arg is not None


def test_status_change_commit_failure_rolls_back_ticket_and_history():
    ticket = make_ticket(status="RESOLVED")
    db = FakeStatusDB(
        ticket,
        commit_error=RuntimeError("commit failed"),
    )

    with pytest.raises(RuntimeError, match="commit failed"):
        service.transition_ticket_status(
            db=db,
            ticket_id=101,
            target_status="IN_PROGRESS",
            current_user=make_user("USER", 5),
        )

    assert db.commits == 1
    assert db.rollbacks == 1
    assert ticket.status == "RESOLVED"
    assert db.added == []
