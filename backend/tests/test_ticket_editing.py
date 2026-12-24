"""普通编辑权限、真实 API、字段快照及事务回归（内存 SQLite）。"""
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Category, Ticket, TicketHistory, User
from app.schemas.ticket import TicketUpdate
from app.services.ticket_service import UnsupportedTicketRoleError, update_ticket
from test_ticket_deletion import engine, client, headers, ADMIN, AGENT, CREATOR, OTHER_USER, DISABLED_ADMIN

URL = "/api/v1/tickets/2"


@pytest.fixture(autouse=True)
def editable_tickets(engine):
    with Session(engine) as db:
        db.add(Category(id=2, name="账号问题"))
        for i, status, owner in ((2, "OPEN", None), (3, "RESOLVED", AGENT), (4, "CLOSED", AGENT)):
            db.add(Ticket(id=i, ticket_no=f"FD-20261221-0000{i}", title="原始标题",
                          description="原描述", status=status, priority="NORMAL",
                          creator_id=CREATOR, assignee_id=owner, category_id=1))
        db.commit()


def saved(engine, tid=2):
    with Session(engine) as db:
        ticket = db.get(Ticket, tid)
        histories = db.scalars(select(TicketHistory).where(TicketHistory.ticket_id == tid)
                               .order_by(TicketHistory.id)).all()
        audits = db.scalars(select(AuditLog).where(AuditLog.resource_type == "ticket",
                              AuditLog.resource_id == str(tid)).order_by(AuditLog.id)).all()
        return ((ticket.title, ticket.description, ticket.category_id, ticket.priority,
                 ticket.status, ticket.assignee_id),
                [(h.action_type, h.field_name, h.old_value, h.new_value, h.operator_id) for h in histories],
                [(a.action, a.actor_user_id, a.details) for a in audits])


def test_creator_can_edit_four_fields_and_keep_business_history(client, engine):
    before = saved(engine)
    body = {"title": "  新标题  ", "description": "新描述", "category_id": 2, "priority": "HIGH",
            "expected": dict(zip(("title", "description", "category_id", "priority"), before[0][:4]))}
    result = client.patch(URL, headers=headers(CREATOR), json=body)
    assert result.status_code == 200, result.text
    fields, history, audits = saved(engine)
    assert fields == ("新标题", "新描述", 2, "HIGH", "OPEN", None)
    assert {h[1] for h in history} == {"title", "description", "category_id", "priority"}
    assert all(h[0] == "UPDATE" and h[-1] == CREATOR for h in history)
    assert audits == [("ticket.updated", CREATOR, {"changed_fields": ["category_id", "description", "priority", "title"]})]
    # 网络重试和无变化提交不会产生重复历史或审计。
    assert client.patch(URL, headers=headers(CREATOR), json=body).status_code == 200
    assert client.patch(URL, headers=headers(CREATOR), json={"title": "新标题"}).status_code == 200
    assert saved(engine) == (fields, history, audits)


@pytest.mark.parametrize("actor,tid,code", [
    (OTHER_USER, 2, 404), (CREATOR, 1, 404), (CREATOR, 3, 404),
    (AGENT, 1, 403), (AGENT, 2, 403), (AGENT, 4, 403),
    (ADMIN, 4, 409), (DISABLED_ADMIN, 2, 401),
])
def test_manual_edit_role_and_status_matrix(client, engine, actor, tid, code):
    before = saved(engine, tid)
    result = client.patch(f"/api/v1/tickets/{tid}", headers=headers(actor), json={"title": "越权"})
    assert result.status_code == code
    assert saved(engine, tid) == before


def test_admin_basic_fields_resolved_and_priority_dedicated(client, engine):
    url = "/api/v1/tickets/3"
    before = saved(engine, 3)
    result = client.patch(url, headers=headers(ADMIN), json={"title": "禁止部分保存", "priority": "HIGH"})
    assert result.status_code == 403 and saved(engine, 3) == before
    assert client.patch(url, headers=headers(ADMIN), json={"title": "管理员修订", "priority": "NORMAL",
                        "category_id": 2, "description": "修订描述"}).status_code == 200
    fields, history, audit = saved(engine, 3)
    assert fields == ("管理员修订", "修订描述", 2, "NORMAL", "RESOLVED", AGENT)
    assert {h[1] for h in history} == {"title", "description", "category_id"}
    assert audit[0][2]["changed_fields"] == ["category_id", "description", "title"]


def test_stale_edit_conflict_is_atomic_but_unrelated_fields_do_not_conflict(client, engine):
    first = {"title": "管理员修改", "expected": {"title": "原始标题"}}
    assert client.patch(URL, headers=headers(ADMIN), json=first).status_code == 200
    before = saved(engine)
    stale = {"title": "覆盖管理员", "description": "也不应写入",
             "expected": {"title": "原始标题", "description": "原描述"}}
    assert client.patch(URL, headers=headers(CREATOR), json=stale).status_code == 409
    assert saved(engine) == before
    different = {"description": "独立修订描述", "expected": {"description": "原描述"}}
    assert client.patch(URL, headers=headers(CREATOR), json=different).status_code == 200
    assert saved(engine)[0][:2] == ("管理员修改", "独立修订描述")


@pytest.mark.parametrize("data", [
    {}, {"title": "   "}, {"category_id": "2"}, {"title": None}, {"priority": "URGENT"},
    {"title": "新标题", "status": "CLOSED"}, {"title": "新标题", "via_guidance": True},
    {"title": "新标题", "assignee_id": AGENT}, {"deleted_at": None},
    {"title": "新标题", "expected": None}, {"title": "新标题", "expected": {}},
    {"title": "新标题", "expected": {"description": "原描述"}},
    {"title": "新标题", "expected": {"title": None}},
])
def test_field_whitelist_and_expected_validation(client, engine, data):
    before = saved(engine)
    assert client.patch(URL, headers=headers(CREATOR), json=data).status_code == 422
    assert saved(engine) == before


def test_missing_category_and_state_change_cannot_partially_save(client, engine):
    before = saved(engine)
    assert client.patch(URL, headers=headers(CREATOR),
                        json={"title": "不应保存", "category_id": 999}).status_code == 404
    assert saved(engine) == before
    with Session(engine) as db:
        t = db.get(Ticket, 2)
        t.status, t.assignee_id = "ASSIGNED", AGENT
        db.commit()
    before = saved(engine)
    assert client.patch(URL, headers=headers(CREATOR),
                        json={"title": "失效编辑", "expected": {"title": "原始标题"}}).status_code == 404
    assert saved(engine) == before


@pytest.mark.parametrize("table", ["ticket_histories", "audit_logs"])
def test_history_or_audit_write_failure_rolls_back_edit(client, engine, table):
    before = saved(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(f"CREATE TRIGGER reject_edit BEFORE INSERT ON {table} "
                                   "BEGIN SELECT RAISE(ABORT, 'failure'); END")
    response = client.patch(URL, headers=headers(CREATOR), json={"title": "不可部分保存"})
    assert response.status_code == 503
    assert saved(engine) == before


def test_guidance_service_cannot_change_title_or_be_invoked_by_user(engine):
    before = saved(engine, 1)
    with Session(engine) as db:
        with pytest.raises(UnsupportedTicketRoleError):
            update_ticket(db, TicketUpdate(title="非法建议"), db.get(User, AGENT), 1, via_guidance=True)
        with pytest.raises(UnsupportedTicketRoleError):
            update_ticket(db, TicketUpdate(priority="HIGH"), db.get(User, CREATOR), 1, via_guidance=True)
    assert saved(engine, 1) == before
