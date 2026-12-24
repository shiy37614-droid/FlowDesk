"""催办及超时升级测试。只使用内存 SQLite。"""
from datetime import datetime, timedelta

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

from app.services.sla_notification_service import _notification_payload
from app.services import ticket_urge

URL = "/api/v1/tickets/7"
REASON = "  请在例会前告知进度。  "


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
        for i, role in enumerate((1, 2, 3, 2, 2, 3), start=1):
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

    actor_id = 3

    def actor(db: Session = Depends(get_db)):
        return db.get(User, actor_id)

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = actor
    with TestClient(app) as client:
        def send(user=3, reason=REASON, *, read=None):
            nonlocal actor_id
            actor_id = user
            if read is not None:
                return client.get(read)
            return client.post(URL + "/urge", json={"reason": reason})
        yield send


def set_ticket(engine, status, owner):
    with Session(engine) as db:
        ticket = db.get(Ticket, 7)
        ticket.status, ticket.assignee_id = status, owner
        db.commit()


def records(engine):
    with Session(engine) as db:
        return tuple(list(db.scalars(select(model).order_by(model.id)))
                     for model in (TicketHistory, Notification, AuditLog))


@pytest.mark.parametrize("state,owner,recipient", [
    ("OPEN", None, 1), ("ASSIGNED", 2, 2), ("IN_PROGRESS", 4, 4), ("ASSIGNED", 5, 1),
])
def test_success_and_lists(engine, api, state, owner, recipient):
    set_ticket(engine, state, owner)
    assert api(read=URL).json()["urge_count"] == 0
    result = api()
    assert result.status_code == 200, result.text
    body = result.json()
    assert (body["status"], body["assignee_id"], body["urge_count"]) == (state, owner, 1)
    assert 1790 < body["urge_retry_after"] <= 1800
    (history,), (notice,), (audit,) = records(engine)
    assert (history.action_type, history.operator_id, history.new_value) == ("URGE", 3, REASON.strip())
    assert (notice.user_id, notice.notification_type, notice.link_url) == (recipient, "TICKET_URGED", "/tickets/7")
    assert audit.action == "ticket.urged" and audit.details["history_id"] == history.id
    assert REASON.strip() not in notice.message + str(audit.details)
    for user in (3, 1, recipient):
        listed = api(user, read="/api/v1/tickets").json()["items"]
        assert len(listed) == 1 and listed[0]["urge_count"] == 1
        assert api(user, read=URL).json()["urge_count"] == 1
    assert api(6, read="/api/v1/tickets").json()["items"] == []
    assert api(read=URL + "/histories").json()["items"][0]["new_value"] == REASON.strip()


@pytest.mark.parametrize("user,reason,code", [
    (1, REASON, 403), (2, REASON, 403), (6, REASON, 404),
    (3, "   ", 422), (3, "长" * 301, 422), (3, None, 422),
])
def test_invalid_request(engine, api, user, reason, code):
    assert api(user, reason).status_code == code
    assert records(engine) == ([], [], [])


@pytest.mark.parametrize("status", ["RESOLVED", "CLOSED", "deleted"])
def test_unavailable(engine, api, status):
    if status == "deleted":
        with Session(engine) as db:
            db.get(Ticket, 7).deleted_at = datetime(2026, 1, 1)
            db.commit()
    else:
        set_ticket(engine, status, 2)
    assert api().status_code == (404 if status == "deleted" else 409)
    assert records(engine) == ([], [], [])


def test_no_enabled_admin(engine, api):
    set_ticket(engine, "OPEN", None)
    with Session(engine) as db:
        db.get(User, 1).is_active = False
        db.commit()
    assert api().status_code == 503
    assert records(engine) == ([], [], [])


def test_cooldown_and_new_owner(engine, api, monkeypatch):
    now = datetime(2026, 12, 21, 8)
    monkeypatch.setattr(ticket_urge, "_now", lambda: now)
    assert api().status_code == 200
    set_ticket(engine, "IN_PROGRESS", 4)
    now += timedelta(seconds=1799)
    again = api()
    assert again.status_code == 429 and again.headers["Retry-After"] == "1"
    assert [len(items) for items in records(engine)] == [1, 1, 1]
    now += timedelta(seconds=1)
    assert api().json()["urge_count"] == 2
    history, notices, audit = records(engine)
    assert [n.user_id for n in notices] == [2, 4]
    assert len(history) == len(audit) == 2


@pytest.mark.parametrize("table", ["ticket_histories", "notifications", "audit_logs"])
def test_rollback(engine, api, table):
    with engine.begin() as conn:
        conn.exec_driver_sql(f"""CREATE TRIGGER reject_insert BEFORE INSERT ON {table}
            BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
    assert api().status_code == 503
    assert records(engine) == ([], [], [])


@pytest.mark.parametrize("metric", ["first_response", "resolution"])
def test_sla_escalations_reuse_original_event_keys(metric):
    args = dict(user_id=1, ticket_id=7, ticket_no="FD-7", priority="NORMAL", metric=metric)
    plain = _notification_payload(**args, event="breached")
    admin = _notification_payload(**args, event="breached", escalate=True, assigned=True)
    unassigned = _notification_payload(**args, event="breached", escalate=True)
    warning = _notification_payload(**args, event="warning", escalate=True)
    assert plain["event_key"] == admin["event_key"] == unassigned["event_key"]
    assert "超时升级" in admin["title"] and "转派" in admin["message"]
    assert "分配负责人" in unassigned["message"]
    assert "升级" not in plain["title"] + warning["title"]
