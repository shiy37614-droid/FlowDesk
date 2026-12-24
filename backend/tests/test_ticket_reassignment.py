"""不连接本机 MySQL。以独立会话检查转派提交后的四张业务表。"""
from datetime import datetime

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.api.v1.tickets import router
from app.db.base import Base
from app.db.session import get_db
from app.models import AuditLog, Category, Notification, Role, Ticket, TicketHistory, User

URL = "/api/v1/tickets/7"
BODY = dict(assignee_id=4, expected_assignee_id=2, expected_status="ASSIGNED", reason="  网络组接手  ")


@pytest.fixture
def engine():
    db = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(db, "before_cursor_execute", retval=True)
    def adapt_sqlite(conn, cursor, sql, params, context, many):
        if sql.lstrip().startswith("CREATE TABLE"):
            sql = sql.replace(" ON UPDATE CURRENT_TIMESTAMP", "")
            if sql.lstrip().startswith("CREATE TABLE notifications ("):
                sql = sql.replace("id BIGINT NOT NULL,", "id INTEGER NOT NULL,", 1)
        return sql, params

    Base.metadata.create_all(db)
    try:
        yield db
    finally:
        db.dispose()


@pytest.fixture
def api(engine):
    with Session(engine) as db:
        for i, role in enumerate(("ADMIN", "AGENT", "USER"), start=1):
            db.add(Role(id=i, code=role, name=role))
        db.add(Category(id=1, name="网络"))
        db.flush()
        for i, role in enumerate((1, 2, 3, 2, 2, 2), start=1):
            db.add(User(id=i, username=f"test{i}", role_id=role, display_name=f"测试{i}",
                        password_hash="unused", is_active=i != 5))
        db.flush()
        db.add(Ticket(id=7, creator_id=3, assignee_id=2, category_id=1, ticket_no="FD-7",
                      status="ASSIGNED", priority="NORMAL", title="网络", description="故障"))
        db.commit()
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    actor_id = 1

    def actor(db: Session = Depends(get_db)):
        return db.get(User, actor_id)

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = actor
    with TestClient(app) as client:
        def call(user=1, body=BODY, path="/reassign"):
            nonlocal actor_id
            actor_id = user
            if body is None:
                return client.get(URL + path)
            return client.patch(URL + path, json=body)
        yield call


def snapshot(engine):
    with Session(engine) as db:
        ticket = db.get(Ticket, 7)
        return (
            ticket.assignee_id, ticket.status,
            list(db.scalars(select(TicketHistory).order_by(TicketHistory.id))),
            list(db.scalars(select(Notification).order_by(Notification.id))),
            list(db.scalars(select(AuditLog).order_by(AuditLog.id))),
        )


@pytest.mark.parametrize("state", ["ASSIGNED", "IN_PROGRESS"])
def test_reassign_preserves_state_and_visibility(engine, api, state):
    with Session(engine) as db:
        db.get(Ticket, 7).status = state
        db.commit()
    result = api(body=BODY | {"expected_status": state})
    assert result.status_code == 200, result.text
    assert result.json()["status"] == state and result.json()["assignee_id"] == 4
    owner, actual, (history,), (notice,), (audit,) = snapshot(engine)
    assert (owner, actual) == (4, state)
    assert (history.action_type, history.field_name, history.old_value, history.new_value,
            history.operator_id) == ("ASSIGN", "assignee_id", 2, 4, 1)
    assert (notice.user_id, notice.link_url, notice.is_read) == (4, "/tickets/7", False)
    assert (audit.action, audit.resource_id, audit.actor_user_id) == ("ticket.reassigned", "7", 1)
    assert audit.details == dict(previous_assignee_id=2, assignee_id=4, status=state,
                                 reason="网络组接手", history_id=history.id)
    assert api(2, None, "").status_code == 404
    assert api(4, None, "").status_code == 200
    public = api(3, None, "/histories")
    assert public.status_code == 200
    assert "网络组接手" not in public.text + notice.message
    assert api(4, {"status": "IN_PROGRESS" if state == "ASSIGNED" else "RESOLVED"},
               "/status").status_code == 200


@pytest.mark.parametrize("actor,changes,code", [
    (2, {}, 403), (3, {}, 403), (1, {"assignee_id": 2}, 422),
    (1, {"assignee_id": 5}, 422), (1, {"assignee_id": 3}, 422),
    (1, {"assignee_id": 99}, 422), (1, {"assignee_id": True}, 422),
    (1, {"reason": "   "}, 422), (1, {"reason": "长" * 301}, 422),
    (1, {"expected_assignee_id": 6}, 409), (1, {"expected_status": "IN_PROGRESS"}, 409),
    (1, {"status": "CLOSED"}, 422),
])
def test_rejection_is_atomic(engine, api, actor, changes, code):
    assert api(actor, BODY | changes).status_code == code
    assert snapshot(engine) == (2, "ASSIGNED", [], [], [])


@pytest.mark.parametrize("state", ["OPEN", "RESOLVED", "CLOSED", "deleted"])
def test_non_transferable_ticket(engine, api, state):
    with Session(engine) as db:
        ticket = db.get(Ticket, 7)
        if state == "deleted":
            ticket.deleted_at = datetime(2026, 1, 1)
        else:
            ticket.status = state
            if state == "OPEN":
                ticket.assignee_id = None
        db.commit()
    before = snapshot(engine)
    assert api().status_code == (404 if state == "deleted" else 409)
    assert snapshot(engine) == before


@pytest.mark.parametrize("table", ["ticket_histories", "notifications", "audit_logs"])
def test_partial_write_rolls_back(engine, api, table):
    with engine.begin() as conn:
        conn.exec_driver_sql(f"""CREATE TRIGGER reject_insert BEFORE INSERT ON {table}
            BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
    assert api().status_code == 503
    assert snapshot(engine) == (2, "ASSIGNED", [], [], [])


def test_stale_request_and_return_to_same_agent(engine, api):
    assert api(body={"assignee_id": 4}, path="/assign").status_code == 409
    assert api().status_code == 200
    assert api(body=BODY | {"assignee_id": 6}).status_code == 409
    assert api(body=BODY | {"expected_assignee_id": 4, "assignee_id": 2}).status_code == 200
    assert api().status_code == 200
    owner, state, history, notices, audit = snapshot(engine)
    assert (owner, state) == (4, "ASSIGNED")
    assert [n.user_id for n in notices] == [4, 2, 4]
    assert len({n.event_key for n in notices}) == len(history) == len(audit) == 3
