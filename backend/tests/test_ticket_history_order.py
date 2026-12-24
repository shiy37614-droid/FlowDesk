"""操作历史的默认排序、最新优先与分页。只使用内存 SQLite。"""
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.api.v1.tickets import router
from app.db.base import Base
from app.db.session import get_db
from app.models import Category, Role, Ticket, TicketHistory, User

URL = "/api/v1/tickets/1/histories"


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def adapt_timestamp(conn, cursor, sql, params, context, many):
        if sql.lstrip().startswith("CREATE TABLE"):
            sql = sql.replace(" ON UPDATE CURRENT_TIMESTAMP", "")
        return sql, params

    Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    with Session(engine) as db:
        db.add(Role(id=1, code="USER", name="用户"))
        db.add(User(id=1, username="creator", display_name="创建人", role_id=1,
                    password_hash="unused"))
        db.add(Category(id=1, name="网络问题"))
        db.add(Ticket(id=1, ticket_no="FD-1", title="网络", description="连接异常",
                      priority="NORMAL", status="OPEN", creator_id=1, category_id=1))
        db.flush()
        # 每两条同秒，且最高 ID 并非最新记录，验证时间和 ID 两级排序。
        for i in range(1, 24):
            db.add(TicketHistory(
                id=i, ticket_id=1, operator_id=1, action_type="UPDATE", field_name="title",
                old_value="旧标题", new_value="新标题",
                created_at=datetime(2026, 1, 1) + timedelta(seconds=(i - 1) // 2 if i < 23 else -1),
            ))
        db.commit()
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: db.get(User, 1)
        with TestClient(app) as http:
            yield http
    engine.dispose()


@pytest.mark.parametrize("params,first", [({}, [23, 1]), ({"newest_first": True}, [22, 21])])
def test_order_across_pages(client, params, first):
    ids = []
    for page in (1, 2):
        response = client.get(URL, params={**params, "page": page, "page_size": 20})
        assert response.status_code == 200
        data = response.json()
        assert (data["page"], data["total"], data["total_pages"]) == (page, 23, 2)
        ids.extend(item["id"] for item in data["items"])
    assert ids[:2] == first
    chronological = [23, *range(1, 23)]
    assert ids == (chronological[::-1] if params else chronological)


def test_invalid_sort_flag(client):
    assert client.get(URL, params={"newest_first": "invalid"}).status_code == 422
