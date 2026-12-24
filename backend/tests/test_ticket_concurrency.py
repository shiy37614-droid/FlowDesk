"""L05 单进程业务回归：SQLite 不等价于真实 MySQL 并发锁测试。"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import AuditLog, Ticket, TicketHistory, User
from app.schemas.user import AdminUserUpdate
from app.services import ticket_service as tickets
from app.services.user_service import (
    ManagedUserHasActiveTicketsError, set_managed_user_active, update_managed_user,
)
from test_ticket_service import FakeConnection, FakeLockDB
from test_ticket_workflow_api import (
    ADMIN, AGENT, CREATOR, OTHER_AGENT, engine, request_as, resolved,
)


def make_open(request_as):
    return request_as(CREATOR, "", {
        "title": "L05 编辑测试", "description": "仅用于测试", "category_id": 1,
    }, 201)["id"]


def state_and_logs(engine, ticket_id):
    with Session(engine) as db:
        ticket = db.get(Ticket, ticket_id)
        history = [(h.action_type, h.field_name, h.old_value, h.new_value)
                   for h in db.scalars(select(TicketHistory).where(TicketHistory.ticket_id == ticket_id)
                                       .order_by(TicketHistory.id))]
        audit = [(a.action, a.details, a.actor_user_id)
                 for a in db.scalars(select(AuditLog).where(AuditLog.resource_type == "ticket",
                                                           AuditLog.resource_id == str(ticket_id))
                                     .order_by(AuditLog.id))]
        return (ticket.status, ticket.assignee_id, history, audit)


@pytest.mark.parametrize("expected", [
    {"expected_status": "ASSIGNED", "expected_assignee_id": AGENT},
    {"expected_status": "RESOLVED", "expected_assignee_id": OTHER_AGENT},
])
def test_stale_confirm_rejected_even_when_target_is_legal(engine, request_as, resolved, expected):
    before = state_and_logs(engine, resolved)
    # RESOLVED -> IN_PROGRESS 合法；如果用户原先确认的是开始处理或旧负责人，则不能执行。
    request_as(ADMIN, f"/{resolved}/status", {"status": "IN_PROGRESS", **expected}, 409)
    assert state_and_logs(engine, resolved) == before
    request_as(ADMIN, f"/{resolved}/status", {
        "status": "IN_PROGRESS", "expected_status": "RESOLVED", "expected_assignee_id": AGENT,
    })
    after = state_and_logs(engine, resolved)
    assert after[:2] == ("IN_PROGRESS", AGENT)
    assert after[2][-1] == ("STATUS_CHANGE", "status", "RESOLVED", "IN_PROGRESS")
    assert after[3][-1] == ("ticket.status_changed", {"from_status": "RESOLVED", "to_status": "IN_PROGRESS"}, ADMIN)


@pytest.mark.parametrize("expected", [
    {"expected_status": "RESOLVED"}, {"expected_assignee_id": AGENT},
    {"expected_status": None, "expected_assignee_id": AGENT},
    {"expected_status": "NONSENSE", "expected_assignee_id": AGENT},
    {"expected_status": "RESOLVED", "expected_assignee_id": "2"},
    {"expected_workflow_revision": "1"},
    {"expected_status": "RESOLVED", "expected_assignee_id": AGENT, "expected_workflow_revision": None},
    {"expected_status": "RESOLVED", "expected_assignee_id": AGENT, "expected_workflow_revision": "01"},
    {"expected_status": "RESOLVED", "expected_assignee_id": AGENT, "expected_workflow_revision": 1},
    {"expected_status": "RESOLVED", "expected_assignee_id": AGENT, "expected_workflow_revision": "18446744073709551616"},
])
def test_partial_or_invalid_confirmation_observation_rejected(engine, request_as, resolved, expected):
    before = state_and_logs(engine, resolved)
    request_as(ADMIN, f"/{resolved}/status", {"status": "IN_PROGRESS", **expected}, 422)
    assert state_and_logs(engine, resolved) == before


def test_single_assignment_rejects_disabled_candidate_then_can_retry(engine, request_as):
    key = make_open(request_as)
    with Session(engine) as db:
        set_managed_user_active(db, AGENT, False, ADMIN)
    before = state_and_logs(engine, key)
    request_as(ADMIN, f"/{key}/assign", {"assignee_id": AGENT}, 422)
    assert state_and_logs(engine, key) == before
    request_as(ADMIN, f"/{key}/assign", {"assignee_id": OTHER_AGENT})
    after = state_and_logs(engine, key)
    assert after[:2] == ("ASSIGNED", OTHER_AGENT)
    assert len(after[2]) == len(before[2]) + 2
    assert after[3][-1] == ("ticket.assigned", {"assignee_id": OTHER_AGENT}, ADMIN)
    request_as(ADMIN, f"/{key}/assign", {"assignee_id": AGENT}, 409)
    assert state_and_logs(engine, key) == after


@pytest.mark.parametrize("operation", ["assign", "status"])
def test_audit_failure_rolls_back_state_change(engine, request_as, resolved, operation):
    key = make_open(request_as) if operation == "assign" else resolved
    before = state_and_logs(engine, key)
    with engine.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER reject_audit BEFORE INSERT ON audit_logs
            BEGIN SELECT RAISE(ABORT, 'test audit failure'); END
        """)
    data = {"assignee_id": AGENT} if operation == "assign" else {"status": "IN_PROGRESS"}
    request_as(ADMIN, f"/{key}/{operation}", data, 503)
    assert state_and_logs(engine, key) == before


@pytest.mark.parametrize("operation", ["disable", "demote"])
def test_unavailable_assignee_prevents_reopen_and_active_assignment_blocks_account_changes(
        engine, request_as, resolved, operation):
    # 已解决工单允许停用/降级；重新打开必须保留原负责人，不能让工单进入无人能处理的状态。
    with Session(engine) as db:
        if operation == "disable":
            set_managed_user_active(db, AGENT, False, ADMIN)
        else:
            update_managed_user(db, AGENT, AdminUserUpdate(role_code="USER"), {"role_code"})
    before = state_and_logs(engine, resolved)
    result = request_as(CREATOR, f"/{resolved}/status", {"status": "IN_PROGRESS"}, 409)
    assert "原负责人" in result["detail"]
    assert state_and_logs(engine, resolved) == before
    with Session(engine) as db:
        if operation == "disable":
            set_managed_user_active(db, AGENT, True, ADMIN)
        else:
            update_managed_user(db, AGENT, AdminUserUpdate(role_code="AGENT"), {"role_code"})
    request_as(CREATOR, f"/{resolved}/status", {"status": "IN_PROGRESS"})
    after = state_and_logs(engine, resolved)
    with Session(engine) as db:
        with pytest.raises(ManagedUserHasActiveTicketsError):
            if operation == "disable":
                set_managed_user_active(db, AGENT, False, ADMIN)
            else:
                update_managed_user(db, AGENT, AdminUserUpdate(role_code="USER"), {"role_code"})
        assert not db.in_transaction()
        assert db.get(User, AGENT).is_active
        assert db.get(User, AGENT).role.code == "AGENT"
    assert state_and_logs(engine, resolved) == after


@pytest.mark.parametrize("suffix", ["1", "00000", "000001", "１２３４５", "12x45"])
def test_invalid_fixed_width_number_rejected(suffix):
    db = SimpleNamespace(scalar=lambda q: "FD-20261221-" + suffix)
    with pytest.raises(tickets.TicketNumberGenerationError):
        tickets._next_ticket_number(db, "FD-20261221-")


def test_utc_day_rollover_and_no_deleted_number_reuse(engine, request_as, monkeypatch):
    class FixedClock:
        current = datetime(2032, 1, 31, 23, 59, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr(tickets, "datetime", FixedClock)
    first = make_open(request_as)
    with Session(engine) as db:
        ticket = db.get(Ticket, first)
        assert ticket.ticket_no == "FD-20320131-00001"
        ticket.deleted_at = FixedClock.current.replace(tzinfo=None)
        db.commit()
    second = make_open(request_as)
    with Session(engine) as db:
        assert db.get(Ticket, second).ticket_no == "FD-20320131-00002"
        db.get(Ticket, second).ticket_no = "FD-20320131-99998"
        db.commit()
    last = make_open(request_as)
    with Session(engine) as db:
        assert db.get(Ticket, last).ticket_no == "FD-20320131-99999"
    request_as(CREATOR, "", {"title": "耗尽", "description": "测试", "category_id": 1}, 503)
    with Session(engine) as db:
        assert not db.scalar(select(Ticket.id).where(Ticket.ticket_no == "FD-20320131-100000"))
    FixedClock.current = datetime(2032, 2, 1, tzinfo=timezone.utc)
    with Session(engine) as db:
        assert tickets._next_ticket_number(db, "FD-20320201-") == "FD-20320201-00001"
    next_day = make_open(request_as)
    with Session(engine) as db:
        assert db.get(Ticket, next_day).ticket_no == "FD-20320201-00001"


def test_lock_failure_rolls_back_before_release():
    trace = []
    connection = FakeConnection([1, 1])
    execute = connection.execute

    def record(statement, params):
        trace.append("acquire" if "GET_LOCK" in str(statement) else "release")
        return execute(statement, params)

    connection.execute = record
    db = FakeLockDB(connection)
    db.rollback = lambda: trace.append("rollback")
    with pytest.raises(RuntimeError, match="transaction failure"):
        with tickets._ticket_number_lock(db, "flowdesk:test"):
            trace.append("write")
            raise RuntimeError("transaction failure")
    assert trace == ["acquire", "write", "rollback", "release"]
    assert connection.closed


def test_uncertain_lock_acquisition_invalidates_connection():
    connection = FakeConnection([])
    def fail(*args):
        raise SQLAlchemyError("connection failed")
    connection.execute = fail
    with pytest.raises(SQLAlchemyError):
        with tickets._ticket_number_lock(FakeLockDB(connection), "flowdesk:test"):
            pytest.fail("must not enter critical section")
    assert connection.invalidated and connection.closed


def test_failed_release_invalidates_connection():
    connection = FakeConnection([1, 0])
    with tickets._ticket_number_lock(FakeLockDB(connection), "flowdesk:test"):
        pass
    assert connection.invalidated and connection.closed


def test_production_advisory_lock_uses_separate_bounded_pool(monkeypatch):
    connection = FakeConnection([1, 1])
    monkeypatch.setattr(tickets.ticket_number_lock_engine, "connect", lambda: connection)
    def fail():
        pytest.fail("business connection pool should not supply advisory lock")
    monkeypatch.setattr(tickets.engine, "connect", fail)
    db = SimpleNamespace(get_bind=lambda: tickets.engine)
    with tickets._ticket_number_lock(db, "flowdesk:test"):
        pass
    assert connection.closed
    assert tickets.ticket_number_lock_engine.pool is not tickets.engine.pool
    assert tickets.ticket_number_lock_engine.pool.size() == 2

def test_workflow_revision_catches_cycle_back_to_same_values(engine, request_as, resolved):
    view = request_as(CREATOR, f"/{resolved}", None)
    old = view["workflow_revision"]
    assert isinstance(old, str) and old.isdigit()
    confirmed = {"expected_status": "RESOLVED", "expected_assignee_id": AGENT,
                 "expected_workflow_revision": old}
    reopened = request_as(CREATOR, f"/{resolved}/status", {"status": "IN_PROGRESS", **confirmed})
    solved = request_as(AGENT, f"/{resolved}/status", {
        "status": "RESOLVED", "expected_status": "IN_PROGRESS", "expected_assignee_id": AGENT,
        "expected_workflow_revision": reopened["workflow_revision"],
    })
    assert int(solved["workflow_revision"]) > int(old)
    before = state_and_logs(engine, resolved)
    request_as(CREATOR, f"/{resolved}/status", {"status": "CLOSED", **confirmed}, 409)
    assert state_and_logs(engine, resolved) == before
    # 普通标题变化不改变 workflow revision。
    request_as(ADMIN, f"/{resolved}", {"title": "新的标题"})
    refreshed = request_as(CREATOR, f"/{resolved}", None)
    assert refreshed["workflow_revision"] == solved["workflow_revision"]
    request_as(CREATOR, f"/{resolved}/status", {
        "status": "CLOSED", **confirmed, "expected_workflow_revision": refreshed["workflow_revision"],
    })


def test_revision_advances_on_first_assignment_and_reassignment(request_as):
    key = make_open(request_as)
    assert request_as(ADMIN, f"/{key}", None)["workflow_revision"] == "0"
    assigned = request_as(ADMIN, f"/{key}/assign", {"assignee_id": AGENT})
    assert int(assigned["workflow_revision"]) > 0
    moved = request_as(ADMIN, f"/{key}/reassign", {
        "assignee_id": OTHER_AGENT, "expected_assignee_id": AGENT,
        "expected_status": "ASSIGNED", "reason": "测试转派",
        "expected_workflow_revision": assigned["workflow_revision"],
    })
    assert int(moved["workflow_revision"]) > int(assigned["workflow_revision"])
    assert request_as(ADMIN, f"/{key}", None)["workflow_revision"] == moved["workflow_revision"]
    back = request_as(ADMIN, f"/{key}/reassign", {
        "assignee_id": AGENT, "expected_assignee_id": OTHER_AGENT,
        "expected_status": "ASSIGNED", "reason": "测试转回",
        "expected_workflow_revision": moved["workflow_revision"],
    })
    request_as(ADMIN, f"/{key}/reassign", {
        "assignee_id": OTHER_AGENT, "expected_assignee_id": AGENT,
        "expected_status": "ASSIGNED", "reason": "过期的转派",
        "expected_workflow_revision": assigned["workflow_revision"],
    }, 409)
    assert request_as(ADMIN, f"/{key}", None)["workflow_revision"] == back["workflow_revision"]
