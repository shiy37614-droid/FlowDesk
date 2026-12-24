"""第八节专项测试：使用独立内存数据库，不读取/修改本地开发库。"""
import csv
import io
from datetime import datetime, timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.dashboard import router as dashboard
from app.api.v1.tickets import router as tickets
from app.db.session import get_db
from app.models import AuditLog, Ticket, TicketHistory, User
from app.services import ticket_export
from test_ticket_batch import engine  # noqa: F401: 复用独立测试数据


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.include_router(tickets)
    app.include_router(dashboard)

    def session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    def actor(user: int = 1, db: Session = Depends(get_db)):
        return db.get(User, user)

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = actor
    with TestClient(app) as api:
        yield api


def export(client, user=1, **body):
    return client.post("/tickets/export", params={"user": user}, json=body)


def rows(response):
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))


def test_export_all_filters_sort_and_names(client, engine):
    params = dict(sort="priority", created_from="2026-01-02T00:00:00+08:00",
                  created_before="2026-01-03T00:00:00+08:00", status="OPEN",
                  priority="NORMAL", category_id=1, unassigned=True)
    listing = client.get("/tickets", params={**params, "page_size": 1}).json()
    assert listing["total"] == 2 and len(listing["items"]) == 1
    res = export(client, fields=["ticket_no", "status", "priority", "category", "creator", "assignee"], **params)
    assert rows(res) == [
        ["工单编号", "工单状态", "优先级", "分类名称", "创建人", "负责人"],
        ["FD-2", "待处理", "普通", "网络", "人员3", "未分配"],
        ["FD-1", "待处理", "普通", "网络", "人员3", "未分配"],
    ]
    assert res.headers["cache-control"] == "no-store"
    assert ".csv" in res.headers["content-disposition"]
    with Session(engine) as db:
        audit = db.scalars(select(AuditLog)).one()
        assert audit.action == "ticket.exported"
        assert audit.details["row_count"] == 2
        assert audit.details["fields"] == ["ticket_no", "status", "priority", "category", "creator", "assignee"]
        assert audit.actor_role == "ADMIN"


def test_agent_scope_and_user_denied(client, engine):
    assert rows(export(client, user=2, fields=["ticket_no", "assignee"])) == [
        ["工单编号", "负责人"], ["FD-6", "人员2"], ["FD-3", "人员2"],
    ]
    assert export(client, user=3, fields=["ticket_no"]).status_code == 403
    assert export(client, user=2, fields=["ticket_no"], assignee_id=4).status_code == 403
    assert export(client, user=2, fields=["ticket_no"], unassigned=True).status_code == 403
    with Session(engine) as db:
        assert len(db.scalars(select(AuditLog)).all()) == 1


@pytest.mark.parametrize("extra", [
    {"fields": []}, {"fields": ["password_hash"]}, {"fields": ["ticket_no", "ticket_no"]},
    {"page": 2}, {"page_size": 1}, {"assignee_id": 2, "unassigned": True},
    {"created_from": "2026-01-01"}, {"created_from": "0001-01-01T00:00:00Z"},
    {"created_from": "2026-01-02T00:00:00Z", "created_before": "2026-01-01T00:00:00Z"},
])
def test_invalid_export_request(client, engine, extra):
    assert export(client, **({"fields": ["ticket_no"]} | extra)).status_code == 422
    with Session(engine) as db:
        assert db.scalars(select(AuditLog)).all() == []


def test_formula_text_unicode_quotes_and_empty(client, engine):
    with Session(engine) as db:
        ticket = db.get(Ticket, 1)
        ticket.title = ' \t=HYPERLINK("test")'
        ticket.description = '第一行, "引号"\n第二行'
        db.get(User, 3).display_name = "＋危险"
        db.commit()
    assert rows(export(client, fields=["title", "description", "creator"], keyword="FD-1")) == [
        ["工单标题", "问题描述", "创建人"],
        ["' \t=HYPERLINK(\"test\")", '第一行, "引号"\n第二行', "'＋危险"],
    ]
    assert rows(export(client, fields=["ticket_no"], keyword="不匹配")) == [["工单编号"]]
    with Session(engine) as db:
        events = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        assert events[0].details["keyword_used"] and "keyword" not in events[0].details["filters"]
        assert events[1].details["row_count"] == 0


def test_urge_filter_and_literal_keyword(client):
    assert rows(export(client, fields=["ticket_no"], urged=True)) == [
        ["工单编号"], ["FD-4"], ["FD-6"], ["FD-1"]]
    assert rows(export(client, fields=["ticket_no"], keyword="100%")) == [["工单编号"], ["FD-2"]]


@pytest.mark.parametrize("limit_name,limit", [("EXPORT_LIMIT", 2), ("EXPORT_MAX_BYTES", 10)])
def test_limit_rejects_without_audit(client, engine, monkeypatch, limit_name, limit):
    monkeypatch.setattr(ticket_export, limit_name, limit)
    res = export(client, fields=["ticket_no"])
    assert res.status_code == 422
    assert res.headers.get("content-disposition") is None
    with Session(engine) as db:
        assert db.scalars(select(AuditLog)).all() == []


def test_audit_failure_blocks_download(client, monkeypatch):
    from app.api.v1 import ticket_export as route
    monkeypatch.setattr(route, "record_audit_event", lambda *a, **k: None)
    assert export(client, fields=["ticket_no"]).status_code == 503


@pytest.fixture
def history(engine):
    with Session(engine) as db:
        for ticket_id, stamp in [
            (1, datetime(2026, 1, 2, 0)), (1, datetime(2026, 1, 3, 0)),
            (3, datetime(2026, 1, 1, 18)), (3, datetime(2026, 1, 2, 2)),
            (4, datetime(2026, 1, 3, 16)), (5, datetime(2026, 1, 2, 3)),
            (6, datetime(2026, 1, 2, 4)), (7, datetime(2026, 1, 1, 15)),
        ]:
            db.add(TicketHistory(ticket_id=ticket_id, operator_id=2, action_type="STATUS_CHANGE",
                                 field_name="status", new_value="RESOLVED", created_at=stamp))
        db.commit()


def report(client, user=1, start="2026-01-02", end="2026-01-03"):
    response = client.get("/dashboard/report", params={"user": user, "start": start, "end": end})
    assert response.status_code == 200, response.text
    return response.json()


def test_report_cohort_vs_events_and_reopened(client, history):
    result = report(client)
    assert result["timezone"] == "UTC"
    assert result["total_created"] == 2  # FD-2, FD-4
    assert result["completed_now"] == 0
    assert result["completion_rate_percent"] == 0
    assert result["first_resolved"] == 3  # FD-1, FD-6, FD-4
    assert result["average_first_resolution_hours"] == 14.67  # 8 + 12 + 24 / 3
    assert result["points"] == [
        {"day": "2026-01-02", "created": 2, "first_resolved": 2},
        {"day": "2026-01-03", "created": 0, "first_resolved": 1},
    ]
    assert result["status_counts"]["OPEN"] == 1
    assert result["status_counts"]["IN_PROGRESS"] == 1
    assert result["priority_counts"]["NORMAL"] == 2


@pytest.mark.parametrize("user,created,resolved", [(2, 0, 1), (3, 1, 2), (6, 1, 1)])
def test_report_role_scope(client, history, user, created, resolved):
    result = report(client, user=user)
    assert result["total_created"] == created
    assert result["first_resolved"] == resolved


def test_empty_report(client):
    result = report(client, start="2026-02-01", end="2026-02-03")
    assert result["total_created"] == 0
    assert result["completion_rate_percent"] is None
    assert result["average_first_resolution_hours"] is None
    assert len(result["points"]) == 3
    assert all(p["created"] == p["first_resolved"] == 0 for p in result["points"])


@pytest.mark.parametrize("date_range", [
    ("2026-01-02", "2026-01-01"), ("2025-01-01", "2026-01-03"),
    ("0001-01-01", "0001-01-02"), ("9999-12-31", "9999-12-31"),
    ("abc", "2026-01-01"),
])
def test_invalid_reports(client, date_range):
    start, end = date_range
    assert client.get("/dashboard/report", params={"start": start, "end": end}).status_code == 422
