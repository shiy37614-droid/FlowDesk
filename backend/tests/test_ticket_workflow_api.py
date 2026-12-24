"""工单流程接口验收。在 backend 下执行 python -m pytest -q tests/test_ticket_workflow_api.py。

仅使用内存 SQLite。注入测试身份，跳过 MySQL 编号锁，不测试登录或并发。
"""
from contextlib import nullcontext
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
from app.models import AuditLog, Category, Role, Ticket, TicketHistory, User
from app.services import ticket_service

ADMIN, AGENT, CREATOR, OTHER_USER, OTHER_AGENT = range(1, 6)
URL = "/api/v1/tickets"


@pytest.fixture
def engine(monkeypatch):
    database = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False},
    )

    @event.listens_for(database, "before_cursor_execute", retval=True)
    def sqlite_ddl(conn, cursor, sql, params, context, many):
        # SQLite 自增主键需要 INTEGER，且不支持 MySQL 的 ON UPDATE 时间戳。
        if sql.lstrip().startswith("CREATE TABLE"):
            sql = sql.replace(" ON UPDATE CURRENT_TIMESTAMP", "")
            if sql.lstrip().startswith(("CREATE TABLE tickets (", "CREATE TABLE notifications (")):
                sql = sql.replace("id BIGINT NOT NULL,", "id INTEGER NOT NULL,", 1)
        return sql, params

    monkeypatch.setattr(ticket_service, "_ticket_number_lock", lambda db, name: nullcontext())
    try:
        Base.metadata.create_all(database)
        yield database
    finally:
        database.dispose()


@pytest.fixture
def request_as(engine):
    with Session(engine) as db:
        for i, role in enumerate(("ADMIN", "AGENT", "USER"), start=1):
            db.add(Role(id=i, code=role, name=role))
        db.add(Category(id=1, name="网络问题"))
        db.flush()
        for i, role_id in enumerate((1, 2, 3, 3, 2), start=1):
            db.add(User(id=i, username=f"user{i}", display_name=f"测试用户{i}",
                        role_id=role_id, password_hash="unused", is_active=True))
        db.commit()

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    def session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    def actor(db: Session = Depends(get_db)):
        return db.get(User, actor_id)

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = actor
    actor_id = None
    with TestClient(app) as client:
        def send(user_id, path, body, expected=200):
            nonlocal actor_id
            actor_id = user_id
            method = "GET" if body is None else ("POST" if not path else "PATCH")
            response = client.request(method, URL + path, json=body)
            assert response.status_code == expected, response.text
            assert "password_hash" not in response.text and "storage_key" not in response.text
            return response.json()

        yield send


def snapshot(engine, ticket_id):
    # 使用新会话核对实际提交的状态、历史和审计，避免只验证接口返回值。
    with Session(engine) as db:
        ticket = db.get(Ticket, ticket_id)
        history = db.scalars(select(TicketHistory).where(
            TicketHistory.ticket_id == ticket_id,
        ).order_by(TicketHistory.id))
        audits = db.scalars(select(AuditLog).where(
            AuditLog.resource_type == "ticket", AuditLog.resource_id == str(ticket_id),
            AuditLog.action == "ticket.status_changed",
        ).order_by(AuditLog.id))
        return (
            ticket.status, ticket.assignee_id,
            [(h.operator_id, h.action_type, h.field_name, h.old_value, h.new_value) for h in history],
            [(a.actor_user_id, a.details) for a in audits],
        )


@pytest.fixture
def resolved(request_as):
    created = request_as(CREATOR, "", {
        "category_id": 1, "title": "网络连接中断", "description": "无法连接办公室网络",
    }, 201)
    assert created["status"] == "OPEN" and created["assignee_id"] is None
    key = created["id"]
    assigned = request_as(ADMIN, f"/{key}/assign", {"assignee_id": AGENT})
    assert assigned["status"] == "ASSIGNED" and assigned["assignee_id"] == AGENT
    for status in ("IN_PROGRESS", "RESOLVED"):
        result = request_as(AGENT, f"/{key}/status", {"status": status})
        assert result["status"] == status and result["assignee_id"] == AGENT
    return key


@pytest.mark.parametrize("reopener", [CREATOR, ADMIN], ids=["creator", "admin"])
def test_reopen_resolve_again_and_close(engine, request_as, resolved, reopener):
    path = f"/{resolved}/status"
    before, owner, history, audits = snapshot(engine, resolved)
    assert (before, owner) == ("RESOLVED", AGENT)
    for actor, after in [(reopener, "IN_PROGRESS"), (AGENT, "RESOLVED"), (CREATOR, "CLOSED")]:
        result = request_as(actor, path, {"status": after})
        assert (result["status"], result["assignee_id"]) == (after, AGENT)
        history.append((actor, "STATUS_CHANGE", "status", before, after))
        audits.append((actor, {"from_status": before, "to_status": after}))
        assert snapshot(engine, resolved) == (after, AGENT, history, audits)
        before = after

    for actor in (CREATOR, ADMIN):
        request_as(actor, path, {"status": "IN_PROGRESS"}, 409)
        assert snapshot(engine, resolved) == ("CLOSED", AGENT, history, audits)


@pytest.mark.parametrize("actor,target,code", [
    (OTHER_USER, "IN_PROGRESS", 403),
    (AGENT, "IN_PROGRESS", 403),
    (OTHER_AGENT, "IN_PROGRESS", 403),
    (AGENT, "CLOSED", 403),
    (CREATOR, "ASSIGNED", 409),
])
def test_rejected_transition_leaves_ticket_unchanged(engine, request_as, resolved, actor, target, code):
    before = snapshot(engine, resolved)
    request_as(actor, f"/{resolved}/status", {"status": target}, code)
    assert snapshot(engine, resolved) == before


def test_deleted_and_missing_ticket(engine, request_as, resolved):
    with Session(engine) as db:
        db.get(Ticket, resolved).deleted_at = datetime(2026, 1, 1)
        db.commit()
    before = snapshot(engine, resolved)
    for key in (resolved, resolved + 1):
        request_as(ADMIN, f"/{key}/status", {"status": "IN_PROGRESS"}, 404)
    assert snapshot(engine, resolved) == before


def test_history_write_failure_rolls_back_status(engine, request_as, resolved):
    before = snapshot(engine, resolved)
    with engine.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TRIGGER reject_history BEFORE INSERT ON ticket_histories
            BEGIN SELECT RAISE(ABORT, 'test history failure'); END
        """)
    request_as(CREATOR, f"/{resolved}/status", {"status": "IN_PROGRESS"}, 503)
    assert snapshot(engine, resolved) == before
