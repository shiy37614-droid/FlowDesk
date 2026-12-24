"""第七节。只在进程内建表，不连接开发数据库。"""
from datetime import datetime, timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.api.v1.tickets import router
from app.db.base import Base
from app.db.session import get_db
from app.models import (AuditLog, Category, EmailOutbox, Notification, Role, Ticket,
                        TicketHistory, TicketStaffNote, User)
from app.services import ticket_batch

URL = "/tickets"
ASSIGN = URL + "/batch/assign"
PRIORITY = URL + "/batch/priority"
PRIVATE = "仅内部可见的调整理由"


def item(i, status="OPEN", agent=None, priority="NORMAL"):
    return dict(ticket_id=i, expected_status=status, expected_assignee_id=agent,
                expected_priority=priority)


assign = {"items": [item(2), item(1)], "assignee_id": 2}
priority = {"items": [item(1), item(3, "ASSIGNED", 2, "LOW")], "priority": "HIGH", "reason": PRIVATE}


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def adapt(conn, cursor, sql, params, context, many):
        if sql.lstrip().startswith("CREATE TABLE"):
            sql = sql.replace(" ON UPDATE CURRENT_TIMESTAMP", "")
            sql = sql.replace("id BIGINT NOT NULL,", "id INTEGER NOT NULL,", 1)
        return sql, params

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for i, code in enumerate(["ADMIN", "AGENT", "USER"], 1):
            db.add(Role(id=i, code=code, name=code))
        db.add_all([Category(id=1, name="网络"), Category(id=2, name="设备")])
        for i, role in enumerate([1, 2, 3, 2, 2, 3], 1):
            db.add(User(id=i, role_id=role, username=f"user{i}", display_name=f"人员{i}",
                        password_hash="unused", email=f"{i}@example.test", is_active=i != 5))
        start = datetime(2026, 1, 1, 16)
        for i, seconds in enumerate([0, 86399, -1, 86400, 0, 0, 0], 1):
            db.add(Ticket(id=i, ticket_no=f"FD-{i}", category_id=2 if i == 7 else 1,
                          title="设备_100%" if i == 2 else "网络", description="测试",
                          creator_id=6 if i == 4 else 3, assignee_id={3: 2, 4: 4, 6: 2}.get(i),
                          status={3: "ASSIGNED", 4: "IN_PROGRESS", 6: "RESOLVED"}.get(i, "OPEN"),
                          priority={3: "LOW", 7: "HIGH"}.get(i, "NORMAL"),
                          created_at=start + timedelta(seconds=seconds),
                          deleted_at=start if i == 5 else None))
        for i in [1, 1, 4, 5, 6]:
            db.add(TicketHistory(ticket_id=i, operator_id=3, action_type="URGE", field_name="urge_reason"))
        db.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def api(engine):
    app = FastAPI()
    app.include_router(router)

    def session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    def actor(user: int = 1, db: Session = Depends(get_db)):
        return db.get(User, user)

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = actor
    with TestClient(app) as client:
        yield client


def ids(api, **params):
    r = api.get(URL, params=params)
    assert r.status_code == 200, r.text
    return [t["id"] for t in r.json()["items"]]


def test_window_sort_search_and_count(api):
    window = dict(created_from="2026-01-02T00:00:00+08:00", created_before="2026-01-03T00:00:00+08:00")
    assert ids(api, **window, status="OPEN", category_id=1, priority="NORMAL") == [2, 1]
    assert ids(api, **window, unassigned=True, urged=False, keyword="100%") == [2]
    assert ids(api, keyword="_") == [2]
    assert ids(api, keyword=" fd-1 ") == [1]
    assert ids(api, sort="oldest", page_size=1) == [3]
    assert ids(api, sort="priority", page_size=1) == [7]
    assert ids(api, sort="priority", page_size=1, page=2) == [4]
    assert ids(api, assignee_id=2, urged=False) == [3]
    assert ids(api, urged=True) == [4, 6, 1]
    page = api.get(URL, params=dict(urged=True, page_size=1, page=3)).json()
    assert page["total"] == page["total_pages"] == 3 and page["items"][0]["urge_count"] == 2


@pytest.mark.parametrize("query", [
    {"created_from": "2026-01-01T00:00:00"},
    {"created_from": "0001-01-01T00:00:00+08:00"},
    {"created_from": "2026-01-02T00:00:00Z", "created_before": "2026-01-01T00:00:00Z"},
    {"unassigned": True, "assignee_id": 2}, {"sort": "invalid"}, {"urged": "other"},
])
def test_bad_query(api, query):
    assert api.get(URL, params=query).status_code == 422


@pytest.mark.parametrize("user", [2, 3])
def test_roles(api, user):
    assert ids(api, user=user, assignee_id=4) == []
    assert ids(api, user=user, urged=True) == ([6] if user == 2 else [6, 1])
    assert api.patch(ASSIGN, params={"user": user}, json=assign).status_code == 403
    assert api.patch(PRIORITY, params={"user": user}, json=priority).status_code == 403


def test_assign_once(api, engine):
    r = api.patch(ASSIGN, json=assign)
    assert r.status_code == 200 and r.json()["count"] == 2
    assert api.patch(ASSIGN, json=assign).status_code == 409
    with Session(engine) as db:
        assert all(db.get(Ticket, i).assignee_id == 2 and db.get(Ticket, i).status == "ASSIGNED"
                   for i in (1, 2))
        assert len(db.scalars(select(TicketHistory).where(TicketHistory.action_type == "ASSIGN")).all()) == 4
        assert len(db.scalars(select(EmailOutbox)).all()) == 4
        logs = db.scalars(select(AuditLog)).all()
        assert len(logs) == 2 and all(log.details["batch_id"] == r.json()["batch_id"] for log in logs)


@pytest.mark.parametrize("target", [1, 3, 5, 99])
def test_target_must_be_active_agent(api, target):
    assert api.patch(ASSIGN, json={**assign, "assignee_id": target}).status_code == 409
    assert ids(api, status="OPEN", category_id=1) == [2, 1]


@pytest.mark.parametrize("items", [[], [item(1), item(1)], [item(i) for i in range(1, 22)],
                                   [item(True)], [item(1, priority="BAD")]])
def test_batch_validation(api, items):
    assert api.patch(ASSIGN, json={**assign, "items": items}).status_code == 422


@pytest.mark.parametrize("other", [item(3, "ASSIGNED", 2, "LOW"), item(5), item(99), item(2, priority="LOW")])
def test_assignment_conflict_never_overwrites(api, engine, other):
    assert api.patch(ASSIGN, json={**assign, "items": [item(1), other]}).status_code == 409
    with Session(engine) as db:
        assert db.get(Ticket, 1).assignee_id is None
        assert db.get(Ticket, 3).assignee_id == 2
        assert db.scalar(select(EmailOutbox)) is db.scalar(select(AuditLog)) is None


def test_priority_private_and_atomic(api, engine):
    result = api.patch(PRIORITY, json=priority)
    assert result.status_code == 200 and PRIVATE not in result.text
    assert api.patch(PRIORITY, json=priority).status_code == 409
    assert PRIVATE not in api.get("/tickets/3/histories?user=3").text
    with Session(engine) as db:
        assert db.get(Ticket, 3).status == "ASSIGNED" and db.get(Ticket, 3).assignee_id == 2
        assert db.get(Ticket, 3).priority == db.get(Ticket, 1).priority == "HIGH"
        notes = db.scalars(select(TicketStaffNote)).all()
        assert len(notes) == 2 and all(n.content == PRIVATE for n in notes)
        notice, = db.scalars(select(Notification))
        assert notice.user_id == 2 and PRIVATE not in notice.message
        logs = db.scalars(select(AuditLog)).all()
        assert len(logs) == 2 and all(PRIVATE not in str(log.details) for log in logs)


@pytest.mark.parametrize("updates,code", [
    ({"priority": "NORMAL"}, 422), ({"reason": "  "}, 422), ({"reason": "字" * 301}, 422),
    ({"items": [item(1), item(6, "RESOLVED", 2)]}, 409),
    ({"items": [item(1), item(3, "ASSIGNED", 4, "LOW")]}, 409),
])
def test_priority_restrictions(api, engine, updates, code):
    assert api.patch(PRIORITY, json={**priority, **updates}).status_code == code
    with Session(engine) as db:
        assert db.get(Ticket, 1).priority == "NORMAL"
        assert db.scalar(select(TicketStaffNote)) is None


def test_rollback_after_second_write(monkeypatch, api, engine):
    apply = ticket_batch.apply_staff_action

    def fail(db, ticket, *args, **kwargs):
        apply(db, ticket, *args, **kwargs)
        db.flush()
        if ticket.id == 3:
            raise SQLAlchemyError("simulated failure")

    monkeypatch.setattr(ticket_batch, "apply_staff_action", fail)
    assert api.patch(PRIORITY, json=priority).status_code == 503
    with Session(engine) as db:
        assert db.get(Ticket, 1).priority == "NORMAL"
        assert db.get(Ticket, 3).priority == "LOW"
        assert db.scalar(select(TicketHistory).where(TicketHistory.action_type != "URGE")) is None
        for model in (TicketStaffNote, AuditLog, Notification):
            assert db.scalar(select(model)) is None
