"""Knowledge API lifecycle and authorization with isolated SQLite data.

This suite uses real ORM queries and audit writes; MySQL-specific DDL/row locks
must also be verified in a MySQL deployment.
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Category, KnowledgeArticle, KnowledgeSource


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    with engine.begin() as conn:
        # Minimal parent table: the complete User model contains MySQL-only ON UPDATE DDL.
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE tickets (id INTEGER PRIMARY KEY)"))
        conn.execute(text("INSERT INTO users (id) VALUES (1), (2), (3)"))
    Base.metadata.create_all(engine, tables=[Category.__table__, KnowledgeArticle.__table__, KnowledgeSource.__table__, AuditLog.__table__])
    with Session(engine) as db:
        db.add_all([Category(id=1, name="网络问题"), Category(id=2, name="账号问题")])
        db.commit()

    identity = {"role": "ADMIN"}
    ids = {"ADMIN": 1, "AGENT": 2, "USER": 3}

    def fake_auth():
        role = identity["role"]
        if role is None:
            raise HTTPException(401)
        return SimpleNamespace(id=ids[role], username=role.lower(), role=SimpleNamespace(code=role))

    def fake_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    old_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_current_user] = fake_auth
    app.dependency_overrides[get_db] = fake_db
    try:
        with TestClient(app) as c:
            yield c, identity, engine
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)
        engine.dispose()


def payload(**changes):
    return dict(category_id=1, title="  WiFi 连接问题  ", summary="检查无线网络", content="重启设备并检查连接。", status="DRAFT") | changes


def test_lifecycle_permissions_and_audit(client):
    c, identity, engine = client
    response = c.post("/api/v1/knowledge", json=payload())
    assert response.status_code == 201, response.text
    article = response.json()
    assert article["title"] == "WiFi 连接问题"
    assert article["category_name"] == "网络问题"
    article_id = article["id"]
    url = f"/api/v1/knowledge/{article_id}"

    for role in ("USER", "AGENT"):
        identity["role"] = role
        assert c.get("/api/v1/knowledge").json()["total"] == 0
        assert c.get("/api/v1/knowledge?status=DRAFT").status_code == 403
        assert c.get(url).status_code == 404
        assert c.post("/api/v1/knowledge", json=payload()).status_code == 403
        assert c.put(url, json=payload(status="PUBLISHED")).status_code == 403

    identity["role"] = "ADMIN"
    assert c.put(url, json=payload(status="PUBLISHED")).status_code == 200
    for role in ("USER", "AGENT"):
        identity["role"] = role
        data = c.get("/api/v1/knowledge?keyword=WiFi").json()
        assert data["total"] == 1
        assert "content" not in data["items"][0]
        assert c.get(url).json()["content"] == "重启设备并检查连接。"

    identity["role"] = "ADMIN"
    assert c.put(url, json=payload(status="ARCHIVED")).status_code == 200
    assert c.get("/api/v1/knowledge?status=ARCHIVED").json()["total"] == 1
    identity["role"] = "USER"
    assert c.get(url).status_code == 404
    assert c.get("/api/v1/knowledge").json()["total"] == 0
    identity["role"] = None
    assert c.get("/api/v1/knowledge").status_code == 401
    assert c.get(url).status_code == 401

    with Session(engine) as db:
        events = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        assert [e.action for e in events] == ["knowledge.created", "knowledge.updated", "knowledge.updated"]
        assert events[-1].details == {"previous_status": "PUBLISHED", "status": "ARCHIVED"}
        assert all("content" not in (e.details or {}) for e in events)


def test_filtering_pagination_and_literal_wildcards(client):
    c, identity, _ = client
    for article in [
        payload(title="网络 100% 修复", status="PUBLISHED"),
        payload(title="普通网络", status="PUBLISHED"),
        payload(title="账号恢复", category_id=2, status="PUBLISHED"),
        payload(title="隐藏网络", status="DRAFT"),
    ]:
        assert c.post("/api/v1/knowledge", json=article).status_code == 201
    identity["role"] = "USER"
    data = c.get("/api/v1/knowledge", params={"category_id": 1, "page_size": 1}).json()
    assert data["total"] == 2 and data["total_pages"] == 2
    assert len(data["items"]) == 1
    second = c.get("/api/v1/knowledge", params={"category_id": 1, "page_size": 1, "page": 2}).json()
    assert second["items"][0]["id"] != data["items"][0]["id"]
    assert c.get("/api/v1/knowledge", params={"keyword": "%"}).json()["total"] == 1
    assert c.get("/api/v1/knowledge", params={"keyword": "重启设备"}).json()["total"] == 3


@pytest.mark.parametrize("changes", [
    {"title": "   "}, {"summary": ""}, {"content": "x" * 12001},
    {"category_id": 0}, {"category_id": 999}, {"status": "INVALID"}, {"created_by": 3},
])
def test_invalid_input(client, changes):
    c, _, _ = client
    assert c.post("/api/v1/knowledge", json=payload(**changes)).status_code == 422


def test_unknown_article(client):
    c, _, _ = client
    assert c.get("/api/v1/knowledge/999").status_code == 404
    assert c.put("/api/v1/knowledge/999", json=payload()).status_code == 404
