from uuid import uuid4

import pytest

from sqlalchemy import select, text

from app.core.security import verify_password
from app.db.session import SessionLocal, engine
from app.models import Role, User
from app.schemas.user import UserCreate
from app.services.user_service import (
    create_user,
    UsernameAlreadyExistsError,
)


@pytest.fixture
def db():
    """限制写入目标。业务层 commit 仅释放保存点，外层事务统一回滚。"""
    if engine.url.database != "flowdesk_init_test":
        pytest.fail("用户写入测试只能使用独立库 flowdesk_init_test。")
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            if conn.scalar(text("SELECT DATABASE()")) != "flowdesk_init_test":
                pytest.fail("当前连接选中的数据库与测试库不符。")
            with SessionLocal(bind=conn, join_transaction_mode="create_savepoint") as session:
                yield session
        finally:
            transaction.rollback()


def test_create_user_success(db):
    username = f"test_{uuid4().hex[:12]}"
    user_data = UserCreate(
        username=username,
        password="TestPass123!",
        display_name="测试用户",
    )

    user = create_user(db, user_data)

    user_role = db.scalar(
        select(Role).where(
            Role.code == "USER"
        )
    )

    assert user.id is not None
    assert user.username == username
    assert user.display_name == "测试用户"

    assert user.role_id == user_role.id

    assert user.password_hash.startswith(
        "$argon2id$"
    )

    assert verify_password(
        "TestPass123!",
        user.password_hash,
    )

    assert not verify_password(
        "WrongPassword",
        user.password_hash,
    )


def test_create_user_rejects_duplicate_username(db):
    username = f"test_{uuid4().hex[:12]}"
    user_data = UserCreate(
        username=username,
        password="TestPass123!",
        display_name="测试用户",
    )

    create_user(db, user_data)

    with pytest.raises(
        UsernameAlreadyExistsError
    ):
        create_user(db, user_data)
