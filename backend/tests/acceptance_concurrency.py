"""显式运行的 MySQL L05 验收。仅专用测试库、无邮件/远程 AI、无清库操作。"""
from concurrent.futures import ThreadPoolExecutor
from os import environ
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models import AuditLog, AutomationRule, Category, Role, Ticket, TicketHistory, User
from app.schemas.ticket import TicketCreate, TicketReassign, TicketUpdate
from app.schemas.user import AdminUserUpdate
from app.services import ticket_service as ts
from app.services.ticket_deletion import delete_ticket
from app.services.ticket_reassignment import reassign_ticket
from app.services.user_service import (
    ManagedUserHasActiveTicketsError, set_managed_user_active, update_managed_user,
)
from scripts.check_schema import check_schema


@pytest.fixture(scope="module")
def context():
    allowed = {"flowdesk_first_run_test", "flowdesk_concurrency_test"}
    name = settings.mysql_database
    if (environ.get("FLOWDESK_RUN_CONCURRENCY_TEST") != "1" or name not in allowed
            or settings.smtp_enabled or settings.ai_enabled):
        pytest.fail("仅允许显式授权的独立测试库，且必须关闭 SMTP 和远程 AI。")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT DATABASE()")) == name
        assert conn.scalar(text("SELECT @@session.time_zone")) == "+00:00"
        assert not check_schema(conn)
    with SessionLocal() as db:
        # 可复用 L01 专用验收库；若出现非验收账号、通知邮箱或启用规则，拒绝写入。
        known = {"first_a", "first_b", "first_admin", "agent_one", "reporter"}
        names = db.scalars(select(User.username)).all()
        assert all(n in known or n.startswith("l05_") for n in names), "发现非验收账号，拒绝执行。"
        assert db.scalar(select(User.id).where(User.email.is_not(None)).limit(1)) is None
        assert db.scalar(select(AutomationRule.id).where(AutomationRule.is_enabled.is_(True)).limit(1)) is None
        roles = dict(db.execute(select(Role.code, Role.id)).all())
        assert {"ADMIN", "AGENT", "USER"} <= roles.keys()
        category = db.scalar(select(Category.id).order_by(Category.id).limit(1))
        assert category is not None
    prefix = "l05_" + uuid4().hex[:12]
    ids = dict(category=category, prefix=prefix, roles=roles)
    for name, role in (("admin", "ADMIN"), ("user", "USER"), ("agent", "AGENT"), ("other", "AGENT")):
        ids[name] = new_account(ids, name, role)
    return ids


def new_account(context, label, role="AGENT"):
    with SessionLocal.begin() as db:
        user = User(username=f"{context['prefix']}_{label}", display_name=f"L05 测试 {label}",
                    role_id=context["roles"][role], password_hash="not-a-valid-login-hash", is_active=True)
        db.add(user)
        db.flush()
        return user.id


def open_ticket(context, label):
    with SessionLocal() as db:
        actor = db.get(User, context["user"])
        return ts.create_ticket(db, TicketCreate(title=f"{context['prefix']} {label}",
                                description="仅限独立验收库", category_id=context["category"]), actor).id


def progress_ticket(context, label, status="IN_PROGRESS", owner=None):
    key = open_ticket(context, label)
    owner = owner or context["agent"]
    with SessionLocal() as db:
        admin = db.get(User, context["admin"])
        ts.assign_ticket(db, key, owner, admin)
        if status in ("IN_PROGRESS", "RESOLVED"):
            ts.transition_ticket_status(db, key, "IN_PROGRESS", admin)
        if status == "RESOLVED":
            ts.transition_ticket_status(db, key, "RESOLVED", admin)
    return key


def race(key, left, right, reject_types, *, allow_db_conflict=False):
    """每个操作由独立 Session 执行；双方都先读取同一个旧工单再竞争行锁。"""
    start = Barrier(2, timeout=15)

    def run(spec):
        actor_id, action = spec
        with SessionLocal() as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            actor = db.get(User, actor_id)
            previous = db.get(Ticket, key)
            assert actor is not None and previous is not None
            start.wait()
            try:
                action(db, actor)
                return "ok"
            except reject_types:
                db.rollback()
                return "rejected"
            except OperationalError as exc:
                db.rollback()
                if allow_db_conflict and exc.orig.args[0] in (1205, 1213):
                    return "db_conflict"
                raise

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(run, item) for item in (left, right)]
        return [j.result(timeout=60) for j in jobs]


def logs(db, key):
    histories = list(db.scalars(select(TicketHistory).where(TicketHistory.ticket_id == key)
                                .order_by(TicketHistory.id)))
    audits = list(db.scalars(select(AuditLog).where(AuditLog.resource_type == "ticket",
                                                  AuditLog.resource_id == str(key))
                             .order_by(AuditLog.id)))
    return histories, audits


def snapshot(context, key):
    with SessionLocal() as db:
        ticket = ts.get_ticket(db, db.get(User, context["admin"]), key, include_workflow_revision=True)
        return (ticket.status, ticket.assignee_id), ticket.workflow_revision


def test_mysql_number_pool_pressure(context):
    # 默认业务池 5 + 10 个 overflow。先让 15 个鉴权读全部占住业务连接，
    # 再同时创建；旧版从同一池取锁连接会耗尽，本版专用池不构成相互等待。
    count = 15
    start = Barrier(count, timeout=30)

    def submit(i):
        with SessionLocal() as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            actor = db.get(User, context["user"])
            start.wait()
            ticket = ts.create_ticket(db, TicketCreate(
                title=f"{context['prefix']} 同时创建 {i}", description="实际 MySQL 取号竞争",
                category_id=context["category"]), actor)
            return ticket.id, ticket.ticket_no

    with ThreadPoolExecutor(max_workers=count) as pool:
        tasks = [pool.submit(submit, i) for i in range(count)]
        created = [task.result(timeout=90) for task in tasks]
    ids, numbers = zip(*created)
    assert len(set(ids)) == len(set(numbers)) == count
    with SessionLocal() as db:
        persisted = db.scalars(
            select(Ticket.ticket_no).join(TicketHistory, TicketHistory.ticket_id == Ticket.id)
            .where(Ticket.id.in_(ids), TicketHistory.action_type == "CREATE")).all()
        assert sorted(persisted) == sorted(numbers)


def test_mysql_assignment_single_winner(context):
    key = open_ticket(context, "并发首次分派")
    results = race(key,
        (context["admin"], lambda db, a: ts.assign_ticket(db, key, context["agent"], a)),
        (context["admin"], lambda db, a: ts.assign_ticket(db, key, context["other"], a)),
        (ts.TicketNotAssignableError,))
    assert sorted(results) == ["ok", "rejected"]
    with SessionLocal() as db:
        ticket = db.get(Ticket, key)
        history, audit = logs(db, key)
        assert ticket.status == "ASSIGNED" and ticket.assignee_id in (context["agent"], context["other"])
        assert len([h for h in history if h.action_type == "ASSIGN"]) == 2
        assert len([a for a in audit if a.action == "ticket.assigned"]) == 1


def test_mysql_close_vs_reopen(context):
    key = progress_ticket(context, "关闭和重新打开", "RESOLVED")
    expected, revision = snapshot(context, key)
    results = race(key,
        (context["user"], lambda db, a: ts.transition_ticket_status(
            db, key, "CLOSED", a, expected=expected, expected_workflow_revision=revision)),
        (context["admin"], lambda db, a: ts.transition_ticket_status(
            db, key, "IN_PROGRESS", a, expected=expected, expected_workflow_revision=revision)),
        (ts.TicketStatusTransitionNotAllowedError,))
    assert sorted(results) == ["ok", "rejected"]
    with SessionLocal() as db:
        ticket = db.get(Ticket, key)
        history, audit = logs(db, key)
        assert ticket.status in ("CLOSED", "IN_PROGRESS")
        assert ticket.assignee_id == context["agent"]
        changes = [h for h in history if h.action_type == "STATUS_CHANGE"]
        audits = [a for a in audit if a.action == "ticket.status_changed"]
        assert len(changes) == len(audits) == 3
        assert (changes[-1].old_value, changes[-1].new_value) == ("RESOLVED", ticket.status)
        assert audits[-1].details == {"from_status": "RESOLVED", "to_status": ticket.status}


def test_mysql_reassign_vs_old_agent_resolve(context):
    key = progress_ticket(context, "转派和解决")
    expected, revision = snapshot(context, key)
    data = TicketReassign(assignee_id=context["other"], expected_assignee_id=context["agent"],
                          expected_status="IN_PROGRESS", reason="并发验收", expected_workflow_revision=revision)
    results = race(key,
        (context["admin"], lambda db, a: reassign_ticket(db, key, data, a)),
        (context["agent"], lambda db, a: ts.transition_ticket_status(
            db, key, "RESOLVED", a, expected=expected, expected_workflow_revision=revision)),
        (ts.TicketNotAssignableError, ts.TicketStatusTransitionForbiddenError,
         ts.TicketStatusTransitionNotAllowedError))
    assert sorted(results) == ["ok", "rejected"]
    with SessionLocal() as db:
        t = db.get(Ticket, key)
        history, audit = logs(db, key)
        assert (t.status, t.assignee_id) in {
            ("IN_PROGRESS", context["other"]), ("RESOLVED", context["agent"]),
        }
        last = audit[-1]
        assert last.action == ("ticket.reassigned" if t.assignee_id == context["other"] else "ticket.status_changed")
        assert history[-1].field_name == ("assignee_id" if last.action == "ticket.reassigned" else "status")


def test_mysql_delete_vs_status(context):
    key = progress_ticket(context, "删除和关闭", "RESOLVED")
    expected, revision = snapshot(context, key)
    results = race(key,
        (context["admin"], lambda db, a: delete_ticket(db, key, a)),
        (context["user"], lambda db, a: ts.transition_ticket_status(
            db, key, "CLOSED", a, expected=expected, expected_workflow_revision=revision)),
        (ts.TicketNotFoundError,))
    assert results[0] == "ok" and results[1] in ("ok", "rejected")
    with SessionLocal() as db:
        ticket = db.get(Ticket, key)
        history, audit = logs(db, key)
        assert ticket.deleted_at is not None
        assert history[-1].action_type == "TICKET_DELETED" and audit[-1].action == "ticket.deleted"
        assert ticket.status == ("CLOSED" if results[1] == "ok" else "RESOLVED")


def test_mysql_double_delete(context):
    key = open_ticket(context, "两次并发删除")
    action = (context["admin"], lambda db, a: delete_ticket(db, key, a))
    results = race(key, action, action, ())
    assert results == ["ok", "ok"]
    with SessionLocal() as db:
        history, audit = logs(db, key)
        assert db.get(Ticket, key).deleted_at is not None
        assert len([h for h in history if h.action_type == "TICKET_DELETED"]) == 1
        assert len([a for a in audit if a.action == "ticket.deleted"]) == 1


def test_mysql_l04_two_edits(context):
    key = open_ticket(context, "编辑竞争")
    with SessionLocal() as db:
        original = db.get(Ticket, key).title
    def edit(label):
        return lambda db, actor: ts.update_ticket(
            db, TicketUpdate(title=label, expected={"title": original}), actor, key)
    results = race(key, (context["user"], edit("用户修改")), (context["admin"], edit("管理员修改")),
                   (ts.TicketEditConflictError,))
    assert sorted(results) == ["ok", "rejected"]
    with SessionLocal() as db:
        history, audit = logs(db, key)
        assert db.get(Ticket, key).title in ("用户修改", "管理员修改")
        assert len([h for h in history if h.action_type == "UPDATE" and h.field_name == "title"]) == 1
        assert len([a for a in audit if a.action == "ticket.updated"]) == 1


@pytest.mark.parametrize("mode", ["disable", "demote", "reopen"])
def test_mysql_account_change_vs_work(context, mode):
    owner = new_account(context, mode)
    key = progress_ticket(context, "重开与停用", "RESOLVED", owner) if mode == "reopen" else open_ticket(context, mode)
    def account_change(db, actor):
        if mode == "demote":
            update_managed_user(db, owner, AdminUserUpdate(role_code="USER"), {"role_code"})
        else:
            set_managed_user_active(db, owner, False, actor.id)
    def work(db, actor):
        if mode == "reopen":
            ts.transition_ticket_status(db, key, "IN_PROGRESS", actor)
        else:
            ts.assign_ticket(db, key, owner, actor)
    results = race(key, (context["admin"], account_change), (context["admin"], work),
                   (ManagedUserHasActiveTicketsError, ts.AssigneeNotAgentError, ts.AssigneeUnavailableError),
                   allow_db_conflict=True)
    assert results.count("ok") == 1 and results[0] != results[1]
    with SessionLocal() as db:
        ticket = db.get(Ticket, key)
        agent = db.get(User, owner)
        available = agent.is_active and agent.role.code == "AGENT"
        if results[0] == "ok":
            assert not available
            assert ticket.status == ("RESOLVED" if mode == "reopen" else "OPEN")
        else:
            assert available and ticket.assignee_id == owner
            assert ticket.status == ("IN_PROGRESS" if mode == "reopen" else "ASSIGNED")
