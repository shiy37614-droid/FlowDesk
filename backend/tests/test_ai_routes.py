"""Offline checks across HTTP endpoints and independent database sessions."""
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import AIUsageRecord, Category, KnowledgeArticle

ADMIN = "/api/v1/ai/admin"
ASSIST = "/api/v1/ai/assist/ticket"
TICKET = {"title": "VPN 连接测试", "description": "模拟内容，请勿写入记录"}


@pytest.fixture
def context(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(text("INSERT INTO users (id) VALUES (1)"))
    Base.metadata.create_all(engine, tables=[Category.__table__, KnowledgeArticle.__table__, AIUsageRecord.__table__])

    def session():
        with Session(engine, autoflush=False) as db:
            yield db

    actor = SimpleNamespace(id=1, username="operator", role=SimpleNamespace(code="ADMIN"))
    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: actor)
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_api_key", SecretStr("mock-credential"))
    monkeypatch.setattr(settings, "ai_api_base_url", "https://example.invalid")
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: pytest.fail("Unexpected provider request"))
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("Unexpected balance request"))
    with TestClient(app) as client:
        yield client, actor, engine
    engine.dispose()


def test_balance_and_local_only_do_not_generate_records(context, monkeypatch):
    client, _, _ = context
    def balance(url, **kwargs):
        assert url.endswith("/user/balance")
        return httpx.Response(200, request=httpx.Request("GET", url), json={
            "is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "1.23"}]})
    monkeypatch.setattr(httpx, "get", balance)
    assert client.get(ADMIN + "/balance").json()["balance_infos"][0]["total_balance"] == "1.23"
    monkeypatch.setattr(settings, "ai_enabled", False)
    result = client.post(ASSIST, json=TICKET).json()
    assert result["engine"] == "LOCAL_RULES" and result["usage_receipt"] is None
    assert client.get(ADMIN + "/records").json()["total"] == 0


@pytest.mark.parametrize("mode,engine,status,code,tokens", [
    ("ok", "REMOTE_AI", "SUCCESS", None, 150),
    ("unknown", "REMOTE_AI", "SUCCESS", None, None),
    ("bad", "LOCAL_FALLBACK", "SUCCESS", "INVALID_RESPONSE", 150),
    ("http", "LOCAL_FALLBACK", "FAILED", "HTTP_429", None),
    ("timeout", "LOCAL_FALLBACK", "FAILED", "TIMEOUT", None),
])
def test_analysis_committed_once(context, monkeypatch, mode, engine, status, code, tokens):
    client, _, _ = context
    def reply(url, **kwargs):
        request = httpx.Request("POST", url)
        if mode == "timeout":
            raise httpx.ReadTimeout("offline")
        if mode == "http":
            return httpx.Response(429, request=request)
        return httpx.Response(200, request=request, json={
            "model": "offline-demo", "choices": [{"message": {"content": "bad" if mode == "bad" else '{"priority":"HIGH"}'}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "prompt_cache_hit_tokens": 20} if tokens else None
        })
    monkeypatch.setattr(httpx, "post", reply)
    result = client.post(ASSIST, json=TICKET).json()
    assert result["engine"] == engine
    overview = client.get(ADMIN + "/overview?period=today").json()
    assert overview["summary"]["total_calls"] == 1
    assert overview["summary"]["total_tokens"] == (tokens or 0)
    records = client.get(ADMIN + "/records", params={"status": status, "start_at": overview["start_at"], "end_at": overview["end_at"]})
    assert records.json()["total"] == 1
    row = records.json()["items"][0]
    assert row["actor_username"] == "operator" and row["error_code"] == code
    assert result["usage_receipt"] == {"record_id": row["id"], "total_tokens": tokens}
    assert "." not in row["created_at"]  # MySQL DATETIME(0) always receives whole UTC seconds.
    assert "mock-credential" not in records.text and TICKET["description"] not in records.text
    assert row["fallback_used"] == (engine == "LOCAL_FALLBACK")


def test_migration_required_before_model_call(context):
    client, _, engine = context
    AIUsageRecord.__table__.drop(engine)
    assert client.post(ASSIST, json=TICKET).status_code == 503


def test_failed_commit_does_not_report_success(context, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    client, _, _ = context
    def fail_commit(self):
        raise SQLAlchemyError("write failed")
    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("offline")
    monkeypatch.setattr(httpx, "post", timeout)
    monkeypatch.setattr(Session, "commit", fail_commit)
    response = client.post(ASSIST, json=TICKET)
    assert response.status_code == 503 and "usage_receipt" not in response.json()
    assert client.get(ADMIN + "/records").json()["total"] == 0


@pytest.mark.parametrize("role", ["USER", "AGENT"])
def test_non_admin_cannot_read_usage(context, role, monkeypatch):
    client, actor, _ = context
    actor.role.code = role
    for resource in ("/balance", "/overview", "/records"):
        assert client.get(ADMIN + resource).status_code == 403
    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("offline")
    monkeypatch.setattr(httpx, "post", timeout)
    assert client.post(ASSIST, json=TICKET).json()["usage_receipt"]["record_id"] is None


def test_mixed_timezones(context):
    client, _, _ = context
    params = {"start_at": "2026-12-18T08:00:00+08:00", "end_at": "2026-12-18T00:01:00"}
    assert client.get(ADMIN + "/records", params=params).status_code == 200
    params["end_at"] = "2026-12-17T23:59:00"
    assert client.get(ADMIN + "/records", params=params).status_code == 422
