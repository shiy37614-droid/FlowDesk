"""内部备注与优先级测试。只使用内存 SQLite。"""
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

from app.models import TicketStaffNote, TicketComment
from scripts.install_staff_notes import install

URL = "/api/v1/tickets/7"
PRIVATE = "仅内部：已联系二线工程师"
CONTEXT = {"expected_status": "ASSIGNED", "expected_assignee_id": 2}
NOTE = {**CONTEXT, "content": PRIVATE}
CHANGE = {**CONTEXT, "expected_priority": "NORMAL", "priority": "HIGH", "reason": PRIVATE}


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
        def send(user=1, body=None, *, path="/staff-notes", method=None):
            nonlocal actor_id
            actor_id = user
            verb = method or ("GET" if body is None else "PATCH" if path == "/priority" else "POST")
            return client.request(verb, URL + path, json=body)
        yield send


def test_install_does_not_replace_existing_notes(engine, api):
    assert api(2, NOTE).status_code == 201
    assert install(engine) is True
    assert api().json()["items"][0]["content"] == PRIVATE


@pytest.mark.parametrize("author,recipient", [(1, 2), (2, 1)])
def test_private_handover(engine, api, author, recipient):
    response = api(author, {**NOTE, "content": "  " + PRIVATE + "  "})
    assert response.status_code == 201, response.text
    assert PRIVATE not in response.text
    page = api(recipient)
    assert page.headers["cache-control"] == "no-store"
    item, = page.json()["items"]
    assert item["author_id"] == author and item["content"] == PRIVATE
    assert item["created_at"].endswith("Z")
    for path in ("", "/comments", "/histories"):
        result = api(3, path=path)
        assert result.status_code == 200 and PRIVATE not in result.text
    with Session(engine) as db:
        assert db.scalar(select(TicketComment)) is None
        assert db.scalar(select(TicketHistory)) is None
        notice, = db.scalars(select(Notification))
        log, = db.scalars(select(AuditLog))
        assert notice.user_id == recipient and notice.link_url == "/tickets/7"
        assert PRIVATE not in notice.message + str(log.details) + log.description
        assert log.action == "ticket.staff_note"


@pytest.mark.parametrize("user,code", [(3, 403), (4, 404), (6, 403)])
def test_note_scope(api, user, code):
    assert api(user).status_code == code
    assert api(user, NOTE).status_code == code
    assert api().json()["items"] == []


def test_transfer_access_and_stale_submit(engine, api):
    assert api(2, NOTE).status_code == 201
    with Session(engine) as db:
        db.get(Ticket, 7).assignee_id = 4
        db.commit()
    assert api(2).status_code == 404
    assert api(2, NOTE).status_code == 404
    assert api(4).json()["items"][0]["content"] == PRIVATE
    assert api(1, NOTE).status_code == 409
    assert api(1, CHANGE, path="/priority").status_code == 409


def test_priority_change_keeps_reason_private(engine, api):
    response = api(1, CHANGE, path="/priority")
    assert response.status_code == 200, response.text
    assert response.json()["priority"] == "HIGH"
    assert PRIVATE not in response.text
    history, = api(3, path="/histories").json()["items"]
    assert (history["field_name"], history["old_value"], history["new_value"]) == ("priority", "NORMAL", "HIGH")
    assert PRIVATE not in str(history)
    assert api(2).json()["items"][0]["content"] == PRIVATE
    assert api(1, CHANGE, path="/priority").status_code == 409
    with Session(engine) as db:
        ticket = db.get(Ticket, 7)
        assert (ticket.status, ticket.priority, ticket.assignee_id) == ("ASSIGNED", "HIGH", 2)
        notice, = db.scalars(select(Notification))
        audit, = db.scalars(select(AuditLog))
        assert notice.user_id == 2 and audit.action == "ticket.priority_changed"
        assert PRIVATE not in notice.message + str(audit.details)


@pytest.mark.parametrize("user", [2, 3, 4])
def test_priority_admin_only(api, user):
    assert api(user, CHANGE, path="/priority").status_code == 403


@pytest.mark.parametrize("user", [1, 2])
def test_staff_manual_changes_use_dedicated_route(api, user):
    assert api(user, {"priority": "HIGH"}, path="", method="PATCH").status_code == 403


@pytest.mark.parametrize("body,code", [
    ({"reason": "  "}, 422), ({"priority": "NORMAL"}, 422), ({"priority": "urgent"}, 422),
    ({"expected_status": "OPEN"}, 409), ({"expected_priority": "LOW"}, 409),
    ({"reason": "长" * 301}, 422),
])
def test_invalid_priority(api, body, code):
    assert api(1, {**CHANGE, **body}, path="/priority").status_code == code
    assert not api().json()["items"]


@pytest.mark.parametrize("content", ["   ", "长" * 2001])
def test_invalid_note(api, content):
    assert api(1, {**NOTE, "content": content}).status_code == 422


@pytest.mark.parametrize("state", ["CLOSED", "RESOLVED", "deleted"])
def test_read_only_or_deleted(engine, api, state):
    with Session(engine) as db:
        ticket = db.get(Ticket, 7)
        if state == "deleted":
            ticket.deleted_at = datetime(2026, 1, 2)
        else:
            ticket.status = state
        db.commit()
    assert api().status_code == (404 if state == "deleted" else 200)
    expected = 404 if state == "deleted" else 409
    assert api(1, NOTE).status_code == expected
    assert api(1, CHANGE, path="/priority").status_code == expected


def test_keyset_pagination(api):
    for i in range(11):
        assert api(1, {**NOTE, "content": str(i)}).status_code == 201
    page = api().json()
    assert [n["content"] for n in page["items"]] == [str(i) for i in range(10, 0, -1)]
    assert api(2, NOTE).status_code == 201
    last = api(path=f"/staff-notes?before={page['next_before']}").json()
    assert last["next_before"] is None and last["items"][0]["content"] == "0"


@pytest.mark.parametrize("table", ["ticket_staff_notes", "ticket_histories", "notifications", "audit_logs"])
def test_priority_rollback(engine, api, table):
    with engine.begin() as conn:
        conn.exec_driver_sql(f"""CREATE TRIGGER reject_insert BEFORE INSERT ON {table}
            BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
    assert api(1, CHANGE, path="/priority").status_code == 503
    with Session(engine) as db:
        assert db.get(Ticket, 7).priority == "NORMAL"
        for model in (TicketStaffNote, TicketHistory, Notification, AuditLog):
            assert db.scalar(select(model)) is None
