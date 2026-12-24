"""首次安装回归。使用内存库和真实登录，只替换数据库及 MySQL 的命名锁。"""
from contextlib import nullcontext
from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import verify_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Category, Role, User
from app.services import ticket_service
from scripts.bootstrap_admin import BootstrapError, InitialAdmin, bootstrap_admin, main


@pytest.fixture
def sessions(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def sqlite_ddl(conn, cursor, sql, params, context, many):
        if sql.lstrip().startswith("CREATE TABLE"):
            sql = sql.replace(" ON UPDATE CURRENT_TIMESTAMP", "")
            sql = sql.replace("id BIGINT NOT NULL,", "id INTEGER NOT NULL,", 1)
        return sql, params

    factory = sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(ticket_service, "_ticket_number_lock", lambda db, name: nullcontext())
    monkeypatch.setattr("app.db.session.SessionLocal", factory)

    def database():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    try:
        Base.metadata.create_all(engine)
        with factory.begin() as db:
            for i, code in enumerate(["ADMIN", "USER", "AGENT"], start=31):
                db.add(Role(id=i, name=code, code=code))
            db.add(Category(id=42, name="网络问题"))
        yield factory
    finally:
        engine.dispose()


def account(username=" First_Admin "):
    return InitialAdmin(username=username, display_name="值班主管", password=token_urlsafe(24))


def test_first_admin_is_idempotent_even_if_disabled(sessions):
    first = account()
    with sessions() as db:
        assert bootstrap_admin(db, first)
        assert not bootstrap_admin(db, account())
        assert not bootstrap_admin(db, account("another_admin"))
    with sessions.begin() as db:
        user = db.scalars(select(User)).one()
        assert user.username == "first_admin" and user.role.code == "ADMIN"
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password(first.password.get_secret_value(), user.password_hash)
        original = user.password_hash
        user.is_active = False
    with sessions() as db:
        assert not bootstrap_admin(db, account())
        user = db.scalars(select(User)).one()
        assert not user.is_active and user.password_hash == original
        entry = db.scalars(select(AuditLog)).one()
        assert (entry.action, entry.resource_id) == ("user.admin_bootstrapped", str(user.id))


def test_no_promotion_or_fallback_role(sessions):
    with sessions.begin() as db:
        db.add(User(username="first_admin", role_id=32, display_name="已有用户", password_hash="kept"))
    with sessions() as db, pytest.raises(BootstrapError, match="占用"):
        bootstrap_admin(db, account())
    with sessions.begin() as db:
        user = db.scalars(select(User)).one()
        assert (user.role.code, user.password_hash) == ("USER", "kept")
        db.delete(db.get(Role, 31))
    with sessions() as db, pytest.raises(BootstrapError, match="ADMIN"):
        bootstrap_admin(db, account("new_admin"))


def test_audit_failure_rolls_back_account(sessions):
    with sessions.begin() as db:
        db.connection().exec_driver_sql(
            "CREATE TRIGGER reject_audit BEFORE INSERT ON audit_logs "
            "BEGIN SELECT RAISE(ABORT, 'unavailable'); END"
        )
    with sessions() as db, pytest.raises(IntegrityError):
        bootstrap_admin(db, account())
    with sessions() as db:
        assert db.scalar(select(User.id)) is None


@pytest.mark.parametrize("bad", ["short", " " * 16, "x" * 129])
def test_password_policy(bad):
    with pytest.raises(ValidationError):
        InitialAdmin(username="new_admin", display_name="管理员", password=bad)


def test_cli_does_not_print_password(sessions, monkeypatch, capsys):
    monkeypatch.setenv("FLOWDESK_ADMIN_USERNAME", "new_admin")
    for password, result in [("bad-key", 2), (token_urlsafe(18), 0), (token_urlsafe(18), 0)]:
        monkeypatch.setenv("FLOWDESK_ADMIN_PASSWORD", password)
        assert main([]) == result
        captured = capsys.readouterr()
        assert password not in captured.out + captured.err


def test_duplicate_email_does_not_create_user(sessions):
    with TestClient(app, raise_server_exceptions=False) as client:
        body = dict(username="first_user", display_name="小李", password=token_urlsafe(18),
                    email="Name@EXAMPLE.com")
        assert client.post("/api/v1/auth/register", json=body).status_code == 201
        body.update(username="second_user", email=" name@example.com ")
        result = client.post("/api/v1/auth/register", json=body)
        assert result.status_code == 409
        assert "name@example.com" not in result.text and body["password"] not in result.text
    with sessions() as db:
        assert db.scalars(select(User.username)).all() == ["first_user"]


def test_first_ticket(sessions):
    admin = account()
    with sessions() as db:
        assert bootstrap_admin(db, admin)
    with TestClient(app) as client:
        exercise_workflow(client, admin, 42)


def exercise_workflow(client, admin, category_id):
    """三种角色各自登录，向真实路由发请求。"""
    def send(method, path, headers=None, data=None, expected=200):
        response = client.request(method, "/api/v1" + path, headers=headers, json=data)
        assert response.status_code == expected, (method, path, response.status_code)
        assert "password_hash" not in response.text
        return response.json()

    def login(name, password, role):
        result = send("POST", "/auth/login", data={"username": name, "password": password})
        headers = {"Authorization": "Bearer " + result["access_token"]}
        assert send("GET", "/auth/me", headers)["role_code"] == role
        return headers

    manager = login(admin.username, admin.password.get_secret_value(), "ADMIN")
    staff = dict(username="agent_one", display_name="处理人", role_code="AGENT", password=token_urlsafe(18))
    agent_id = send("POST", "/users/admin", manager, staff, 201)["id"]
    agent = login(staff["username"], staff["password"], "AGENT")
    person = dict(username="reporter", display_name="报修人", password=token_urlsafe(18))
    send("POST", "/auth/register", data={**person, "role_code": "ADMIN"}, expected=422)
    assert send("POST", "/auth/register", data=person, expected=201)["role_code"] == "USER"
    user = login(person["username"], person["password"], "USER")
    for actor in [user, agent]:
        send("GET", "/users/admin", actor, expected=403)

    fields = dict(title="网络异常", description="办公室网络中断", category_id=category_id)
    for actor in [manager, agent]:
        send("POST", "/tickets", actor, fields, 403)
    created = send("POST", "/tickets", user, fields, 201)
    assert created["status"] == "OPEN" and created["assignee_id"] is None
    path = f"/tickets/{created['id']}"
    send("GET", path, agent, expected=404)
    send("PATCH", path, user, {"title": "会议室网络异常"})
    assigned = send("PATCH", path + "/assign", manager, {"assignee_id": agent_id})
    assert assigned["status"] == "ASSIGNED" and assigned["assignee_id"] == agent_id
    for actor, status in [(agent, "IN_PROGRESS"), (agent, "RESOLVED"), (user, "IN_PROGRESS"),
                          (agent, "RESOLVED"), (user, "CLOSED")]:
        assert send("PATCH", path + "/status", actor, {"status": status})["status"] == status
        if status == "IN_PROGRESS" and actor == agent:
            send("POST", path + "/comments", agent, {"content": "正在排查"}, 201)

    history = send("GET", path + "/histories", user)["items"]
    assert [(e["action_type"], e["field_name"]) for e in history[:4]] == [
        ("CREATE", "ticket"), ("UPDATE", "title"), ("ASSIGN", "assignee_id"), ("ASSIGN", "status")]
    assert [e["new_value"] for e in history[4:]] == [
        "IN_PROGRESS", "RESOLVED", "IN_PROGRESS", "RESOLVED", "CLOSED"]
    for actor in [manager, agent, user]:
        send("POST", path + "/comments", actor, {"content": "不应写入"}, 409)
        send("PATCH", path, actor, {"title": "不应写入"}, 404 if actor == user else (403 if actor == agent else 409))
    assert send("GET", path, manager)["title"] == "会议室网络异常"
    assert send("GET", path + "/histories", manager)["items"] == history
    assert send("GET", path + "/comments", user)["total"] == 1
