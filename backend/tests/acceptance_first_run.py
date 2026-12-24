"""一次性 MySQL 验收。仅显式指定本文件才运行，保留数据供检查，不自动清库。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import AuditLog, Category, Role, User
from scripts.bootstrap_admin import bootstrap_admin
from scripts.check_schema import check_schema
from test_first_run import account, exercise_workflow


def test_fresh_mysql_installation():
    name = "flowdesk_first_run_test"
    if settings.mysql_database != name or settings.smtp_enabled or settings.ai_enabled:
        pytest.fail("仅允许专用空库 flowdesk_first_run_test，且必须关闭邮件和远程 AI。")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT DATABASE()")) == name
        assert connection.scalar(text("SELECT @@session.time_zone")) == "+00:00"
        assert not check_schema(connection)
        assert connection.scalar(select(User.id).limit(1)) is None, "库中已有账号，拒绝执行。"
        assert set(connection.scalars(select(Role.code))) == {"ADMIN", "AGENT", "USER"}
        categories = dict(connection.execute(select(Category.name, Category.id)).all())
        assert set(categories) == {"网络问题", "设备故障", "软件问题", "账号问题", "其他问题"}

    for row in (Category(name="网络问题"), Role(name="测试", code="ADMIN")):
        with pytest.raises(IntegrityError) as error, SessionLocal() as db:
            db.add(row)
            db.flush()  # 只检查约束，退出会话时回滚
        assert error.value.orig.args[0] == 1062

    start = Barrier(2, timeout=10)

    def attempt(candidate):
        with SessionLocal() as db:
            start.wait()
            return bootstrap_admin(db, candidate)

    candidates = [account("first_a"), account("first_b")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, candidates))
    assert sorted(results) == [False, True]
    admin = candidates[results.index(True)]
    with SessionLocal() as db:
        assert not bootstrap_admin(db, account(admin.username))
        assert db.scalars(select(User.username)).one() == admin.username
        assert db.scalars(select(AuditLog.action)).one() == "user.admin_bootstrapped"

    with TestClient(app) as client:
        exercise_workflow(client, admin, categories["网络问题"])

    check_concurrent_numbers(categories["网络问题"])
    check_concurrent_deletion(admin.username)


def check_concurrent_numbers(category_id):
    """在取号前都先读一次用户，复现鉴权已建立事务快照的真实顺序。"""
    from app.models import Ticket, TicketHistory
    from app.schemas.ticket import TicketCreate
    from app.services.ticket_service import create_ticket

    start = Barrier(2, timeout=10)

    def submit(index):
        with SessionLocal() as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            reporter = db.scalars(select(User).where(User.username == "reporter")).one()
            start.wait()
            ticket = create_ticket(db, TicketCreate(
                title=f"并发验收 {index}", category_id=category_id, description="同时创建工单"
            ), reporter)
            return ticket.ticket_no

    with ThreadPoolExecutor(max_workers=2) as pool:
        numbers = list(pool.map(submit, range(2)))
    assert len(set(numbers)) == 2
    with SessionLocal() as db:
        saved = db.scalars(
            select(Ticket.ticket_no).join(TicketHistory, TicketHistory.ticket_id == Ticket.id)
            .where(Ticket.ticket_no.in_(numbers), TicketHistory.action_type == "CREATE")
        ).all()
        assert sorted(saved) == sorted(numbers)


def check_concurrent_deletion(admin_username):
    """两个已建立读快照的独立 MySQL 会话同时删除同一张工单。"""
    from app.models import Ticket, TicketHistory
    from app.services.ticket_deletion import delete_ticket

    with SessionLocal() as db:
        ticket_id = db.scalar(select(Ticket.id).where(Ticket.deleted_at.is_(None))
                              .order_by(Ticket.id.desc()).limit(1))
        assert ticket_id is not None

    start = Barrier(2, timeout=10)

    def remove():
        with SessionLocal() as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            actor = db.scalar(select(User).where(User.username == admin_username))
            stale_ticket = db.get(Ticket, ticket_id)
            assert stale_ticket.deleted_at is None
            start.wait()
            delete_ticket(db, ticket_id, actor)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(remove) for _ in range(2)]
        for future in futures:
            future.result(timeout=30)

    with SessionLocal() as db:
        ticket = db.get(Ticket, ticket_id)
        assert ticket.deleted_at is not None
        history = db.scalars(select(TicketHistory).where(
            TicketHistory.ticket_id == ticket_id,
            TicketHistory.action_type == "TICKET_DELETED",
        )).one()
        audit = db.scalars(select(AuditLog).where(
            AuditLog.resource_type == "ticket",
            AuditLog.resource_id == str(ticket_id),
            AuditLog.action == "ticket.deleted",
        )).one()
        assert history.old_value is None
        assert history.new_value == ticket.deleted_at.isoformat() + "Z"
        original = ticket.deleted_at
        assert audit.details["deleted_at"] == history.new_value

    with SessionLocal() as db:
        actor = db.scalar(select(User).where(User.username == admin_username))
        delete_ticket(db, ticket_id, actor)
        assert db.get(Ticket, ticket_id).deleted_at == original
