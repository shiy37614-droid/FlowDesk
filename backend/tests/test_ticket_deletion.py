"""逻辑删除 API 与事务回归：内存 SQLite，不连接开发库或业务库。"""
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1.tickets import router
from app.api.v1.attachments import router as attachments_router
from app.api.v1.ai_assistant import router as ai_router
from app.api.v1.ai_agent import router as agent_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.satisfaction import router as satisfaction_router
from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.models import AuditLog, Category, Role, Ticket, TicketAttachment, TicketComment, TicketHistory, User
from app.services.ticket_deletion import TicketDeletionForbiddenError, delete_ticket

ADMIN, AGENT, CREATOR, OTHER_USER, DISABLED_ADMIN = range(1, 6)
URL = "/api/v1/tickets/1"


@pytest.fixture
def engine():
    database = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False},
    )

    @event.listens_for(database, "before_cursor_execute", retval=True)
    def sqlite_ddl(conn, cursor, sql, params, context, many):
        if sql.lstrip().startswith("CREATE TABLE"):
            sql = sql.replace(" ON UPDATE CURRENT_TIMESTAMP", "")
        return sql, params

    try:
        Base.metadata.create_all(database)
        with Session(database) as db:
            for i, role in enumerate(("ADMIN", "AGENT", "USER"), start=1):
                db.add(Role(id=i, code=role, name=role))
            db.add(Category(id=1, name="网络问题"))
            db.flush()
            for i, role_id in enumerate((1, 2, 3, 3, 1), start=1):
                db.add(User(id=i, username=f"user{i}", display_name=f"测试用户{i}",
                            role_id=role_id, password_hash="unused", is_active=i != DISABLED_ADMIN))
            db.flush()
            db.add(Ticket(
                id=1, ticket_no="FD-20261221-00001", title="网络异常", description="连接中断",
                status="IN_PROGRESS", priority="NORMAL", creator_id=CREATOR,
                assignee_id=AGENT, category_id=1,
            ))
            db.flush()
            db.add(TicketComment(id=1, ticket_id=1, user_id=AGENT, content="已排查"))
            db.add(TicketHistory(ticket_id=1, operator_id=CREATOR, action_type="CREATE",
                                 field_name="ticket", new_value={"status": "OPEN"}))
            db.commit()
        yield database
    finally:
        database.dispose()


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.include_router(attachments_router, prefix="/api/v1")
    for extension in (ai_router, agent_router, knowledge_router, satisfaction_router):
        app.include_router(extension, prefix="/api/v1")

    def session():
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    with TestClient(app) as http:
        yield http


def headers(user_id):
    return {"Authorization": "Bearer " + create_access_token(user_id)}


def snapshot(engine):
    # 独立会话核对实际写入的数据，而不是仅校验 HTTP 状态码。
    with Session(engine) as db:
        ticket = db.get(Ticket, 1)
        histories = db.scalars(select(TicketHistory).order_by(TicketHistory.id)).all()
        audits = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        comment = db.get(TicketComment, 1)
        return {
            "ticket": (ticket.ticket_no, ticket.title, ticket.status, ticket.assignee_id),
            "deleted_at": ticket.deleted_at,
            "histories": [(h.operator_id, h.action_type, h.field_name, h.old_value, h.new_value)
                          for h in histories],
            "audits": [(a.actor_user_id, a.action, a.resource_id, a.details) for a in audits],
            "comment": comment.content,
        }


@pytest.mark.parametrize("user_id,expected", [
    (None, 401), (AGENT, 403), (CREATOR, 403), (OTHER_USER, 403), (DISABLED_ADMIN, 401),
])
def test_delete_requires_active_admin(client, engine, user_id, expected):
    before = snapshot(engine)
    response = client.delete(URL, headers=headers(user_id) if user_id is not None else {})
    assert response.status_code == expected
    assert snapshot(engine) == before


def test_delete_nonexistent_ticket(client, engine):
    before = snapshot(engine)
    assert client.delete("/api/v1/tickets/999", headers=headers(ADMIN)).status_code == 404
    assert snapshot(engine) == before


def test_delete_is_atomic_and_idempotent(client, engine):
    before = snapshot(engine)
    response = client.delete(URL, headers=headers(ADMIN))
    assert response.status_code == 204
    assert response.content == b""

    after = snapshot(engine)
    assert after["ticket"] == before["ticket"]
    assert after["comment"] == before["comment"]
    assert isinstance(after["deleted_at"], datetime)
    assert after["deleted_at"].microsecond == 0
    timestamp = after["deleted_at"].replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    assert after["histories"] == before["histories"] + [
        (ADMIN, "TICKET_DELETED", "deleted_at", None, timestamp),
    ]
    assert after["audits"] == [(ADMIN, "ticket.deleted", "1", {"deleted_at": timestamp})]

    assert client.delete(URL, headers=headers(ADMIN)).status_code == 204
    assert snapshot(engine) == after

    # 沿用原业务查询的有效工单限制；管理员归档必须通过显式查询模式。
    for actor in (CREATOR, AGENT, OTHER_USER, ADMIN):
        authentication = headers(actor)
        result = client.get("/api/v1/tickets", headers=authentication)
        assert result.status_code == 200 and result.json()["total"] == 0
        for suffix in ("", "/comments", "/histories", "/attachments"):
            assert client.get(URL + suffix, headers=authentication).status_code == 404
        assert client.post(URL + "/comments", headers=authentication,
                           json={"content": "禁止新增"}).status_code == 404
    assert client.patch(URL, headers=headers(ADMIN), json={"title": "禁止编辑"}).status_code == 404
    assert client.patch(URL + "/status", headers=headers(AGENT),
                        json={"status": "RESOLVED"}).status_code == 404
    assert snapshot(engine) == after


def test_old_deletion_timestamp_is_not_reset(client, engine):
    # 即使历史删除时间早于当前时间，重试也必须保持原时间。
    assert client.delete(URL, headers=headers(ADMIN)).status_code == 204
    with Session(engine) as db:
        ticket = db.get(Ticket, 1)
        ticket.deleted_at = datetime(2020, 1, 1)
        db.commit()
    before = snapshot(engine)
    assert client.delete(URL, headers=headers(ADMIN)).status_code == 204
    assert snapshot(engine) == before


@pytest.mark.parametrize("table", ["ticket_histories", "audit_logs"])
def test_delete_rolls_back_when_history_or_audit_fails(client, engine, table):
    before = snapshot(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE TRIGGER reject_delete BEFORE INSERT ON {table} "
            "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
        )
    response = client.delete(URL, headers=headers(ADMIN))
    assert response.status_code == 503
    assert "simulated failure" not in response.text
    assert snapshot(engine) == before

    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TRIGGER reject_delete")
    # 模拟失败解除后可以正常重试。
    assert client.delete(URL, headers=headers(ADMIN)).status_code == 204
    assert len(snapshot(engine)["histories"]) == len(before["histories"]) + 1


@pytest.mark.parametrize("actor_id", [AGENT, CREATOR, DISABLED_ADMIN])
def test_service_checks_role_even_without_http_dependency(engine, actor_id):
    before = snapshot(engine)
    with Session(engine) as db, pytest.raises(TicketDeletionForbiddenError):
        delete_ticket(db, 1, db.get(User, actor_id))
    assert snapshot(engine) == before


def test_archive_is_explicit_admin_only_and_preserves_history(client, engine):
    admin = headers(ADMIN)
    with Session(engine) as db:
        db.add(Ticket(id=2, ticket_no="FD-20261221-00002", title="有效网络工单",
                      description="正常", status="OPEN", priority="LOW",
                      creator_id=CREATOR, category_id=1))
        db.commit()
    assert client.delete(URL, headers=admin).status_code == 204
    before = snapshot(engine)
    active = client.get("/api/v1/tickets", headers=admin).json()
    assert [t["id"] for t in active["items"]] == [2]
    archived = client.get("/api/v1/tickets", headers=admin, params={
        "archived": True, "keyword": "网络", "status": "IN_PROGRESS", "page_size": 1,
    })
    assert archived.status_code == 200
    assert archived.json()["total"] == 1
    assert [t["id"] for t in archived.json()["items"]] == [1]
    assert archived.json()["items"][0]["deleted_at"]
    assert client.get("/api/v1/tickets", headers=admin,
                      params={"archived": True, "status": "OPEN"}).json()["total"] == 0
    assert client.get("/api/v1/tickets/2", headers=admin, params={"archived": True}).status_code == 404
    assert client.get(URL, headers=admin, params={"archived": True}).json()["deleted_at"]
    assert client.get(URL + "/comments", headers=admin,
                      params={"archived": True}).json()["items"][0]["content"] == "已排查"
    histories = client.get(URL + "/histories", headers=admin,
                           params={"archived": True, "newest_first": True, "page_size": 1})
    assert histories.json()["total"] == 2
    assert histories.json()["items"][0]["action_type"] == "TICKET_DELETED"
    assert client.get(URL + "/attachments", headers=admin, params={"archived": True}).status_code == 404
    assert client.get(URL + "/staff-notes", headers=admin, params={"archived": True}).status_code == 404
    for actor in (AGENT, CREATOR, OTHER_USER):
        for path in ("/api/v1/tickets", URL, URL + "/comments", URL + "/histories"):
            response = client.get(path, headers=headers(actor), params={"archived": True})
            assert response.status_code == 403
    assert client.get(URL, params={"archived": True}).status_code == 401
    assert snapshot(engine) == before


@pytest.mark.parametrize("method,path,actor,body,expected", [
    ("PATCH", URL, ADMIN, {"title": "禁止修改"}, 404),
    ("PATCH", URL + "/assign", ADMIN, {"assignee_id": AGENT}, 404),
    ("PATCH", URL + "/reassign", ADMIN, {"assignee_id": AGENT, "expected_assignee_id": AGENT,
                                         "expected_status": "IN_PROGRESS", "reason": "测试"}, 404),
    ("PATCH", URL + "/status", ADMIN, {"status": "RESOLVED"}, 404),
    ("POST", URL + "/comments", ADMIN, {"content": "禁止评论"}, 404),
    ("POST", URL + "/staff-notes", ADMIN, {"expected_assignee_id": AGENT,
                                          "expected_status": "IN_PROGRESS", "content": "禁止备注"}, 404),
    ("PATCH", URL + "/priority", ADMIN, {"expected_assignee_id": AGENT,
                                         "expected_status": "IN_PROGRESS", "expected_priority": "NORMAL",
                                         "priority": "HIGH", "reason": "禁止改级"}, 404),
    ("PATCH", "/api/v1/tickets/batch/priority", ADMIN, {
        "items": [{"ticket_id": 1, "expected_assignee_id": AGENT,
                   "expected_status": "IN_PROGRESS", "expected_priority": "NORMAL"}],
        "priority": "HIGH", "reason": "禁止批量改级"}, 409),
    ("POST", URL + "/urge", CREATOR, {"reason": "禁止催办"}, 404),
    ("POST", "/api/v1/ai/assist/tickets/1", ADMIN, {"remote": False}, 404),
    ("POST", "/api/v1/knowledge/tickets/1/preview", ADMIN, {"remote": False}, 404),
    ("POST", "/api/v1/ai/assist/tickets/1/adopt", ADMIN, {
        "priority": "HIGH", "expires": 1, "signature": "0" * 64, "confirmed": True}, 404),
    ("POST", "/api/v1/ai/agent/preview", ADMIN, {"ticket_id": 1, "status": "RESOLVED"}, 404),
    ("POST", "/api/v1/knowledge/tickets/1/submit", ADMIN, {
        "stamp": {"engine": "LOCAL_RULES", "expires": 1, "signature": "0" * 64},
        "article": {"category_id": 1, "title": "测试", "summary": "测试", "content": "测试"},
        "checked": True}, 404),
    ("POST", "/api/v1/satisfaction/tickets/1", CREATOR, {"rating": 5}, 404),
])
def test_archive_query_cannot_enable_writes(client, engine, method, path, actor, body, expected):
    assert client.delete(URL, headers=headers(ADMIN)).status_code == 204
    before = snapshot(engine)
    response = client.request(method, path, json=body, headers=headers(actor),
                              params={"archived": True})
    assert response.status_code == expected, response.text
    assert snapshot(engine) == before


def test_archived_attachment_remains_intact_and_inaccessible(client, engine, monkeypatch):
    from app.services import attachment_service

    def unexpected(*args, **kwargs):
        pytest.fail("不允许访问或写入归档附件的实际文件")

    monkeypatch.setattr(attachment_service, "save_upload_file", unexpected)
    monkeypatch.setattr(attachment_service, "_cleanup_stored_file", unexpected)
    with Session(engine) as db:
        db.add(TicketAttachment(id=10, ticket_id=1, uploader_id=CREATOR,
                                original_filename="test.txt", storage_key="a" * 32,
                                content_type="text/plain", file_size=4))
        db.commit()
    admin = headers(ADMIN)
    assert client.delete(URL, headers=admin).status_code == 204
    for actor in (ADMIN, CREATOR, AGENT):
        auth = headers(actor)
        assert client.get("/api/v1/attachments/10/download", headers=auth).status_code == 404
        assert client.delete("/api/v1/attachments/10", headers=auth).status_code == 404
        response = client.post(URL + "/attachments", headers=auth,
                               files={"upload_file": ("test.txt", b"test", "text/plain")})
        assert response.status_code == 404
    with Session(engine) as db:
        record = db.get(TicketAttachment, 10)
        assert record.deleted_at is None and record.original_filename == "test.txt"


@pytest.mark.parametrize("cleanup_mode", ["normal", "missing", "failure"])
def test_individual_attachment_delete_and_cleanup(client, engine, monkeypatch, tmp_path, caplog, cleanup_mode):
    """独立附件删除：隔离 SQLite 与临时目录，不访问运行时附件。"""
    from app.services import attachment_service, file_storage_service

    monkeypatch.setattr(file_storage_service, "STORAGE_DIR", tmp_path)
    storage_key = "b" * 32
    stored = tmp_path / storage_key
    if cleanup_mode != "missing":
        stored.write_bytes(b"test")
    with Session(engine) as db:
        db.add(TicketAttachment(id=10, ticket_id=1, uploader_id=CREATOR,
                                original_filename="test.txt", storage_key=storage_key,
                                content_type="text/plain", file_size=4))
        db.commit()
    auth = headers(CREATOR)
    list_url = URL + "/attachments"
    attachment_url = "/api/v1/attachments/10"
    assert client.get(list_url, headers=auth).json()["total"] == 1
    assert client.delete(attachment_url, headers=headers(AGENT)).status_code == 403
    if cleanup_mode == "failure":
        def denied(_key):
            raise PermissionError("simulated cleanup failure")
        monkeypatch.setattr(attachment_service, "delete_stored_file", denied)
    assert client.delete(attachment_url, headers=auth).status_code == 204
    assert client.get(list_url, headers=auth).json()["total"] == 0
    assert client.get(attachment_url + "/download", headers=auth).status_code == 404
    with Session(engine) as db:
        assert db.get(TicketAttachment, 10).deleted_at is not None
        assert db.get(Ticket, 1).deleted_at is None
    assert stored.exists() == (cleanup_mode == "failure")
    if cleanup_mode == "failure":
        assert "Failed to clean up attachment file" in caplog.text
    elif cleanup_mode == "missing":
        assert "Stored attachment file was not found" in caplog.text
