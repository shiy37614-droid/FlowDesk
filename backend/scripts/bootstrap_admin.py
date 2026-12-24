"""Create the first FlowDesk administrator locally. No password argument or public API."""
import argparse
import os
import sys
import warnings
from getpass import GetPassWarning, getpass

from pydantic import Field, SecretStr, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import AuditLog, Role, User
from app.schemas.user import UserLogin


class InitialAdmin(UserLogin):
    display_name: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("display_name", mode="before")
    @classmethod
    def trim_display_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def reject_blank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("密码不能全为空白。")
        return value


class BootstrapError(Exception):
    """A safe explanation for the operator."""


def bootstrap_admin(db: Session, account: InitialAdmin) -> bool:
    """Use a fresh session. Return False when an administrator already exists."""
    from app.core.security import hash_password

    with db.begin():
        # 首次运行时 users 可能一行都没有。所有初始化进程先锁同一条角色记录。
        role = db.scalar(select(Role).where(Role.code == "ADMIN").with_for_update())
        if role is None or role.code != "ADMIN":
            raise BootstrapError("缺少标准 ADMIN 角色，请先检查 database/seed.sql。")

        existing = db.scalar(
            select(User.id).where(User.role_id == role.id).limit(1).with_for_update()
        )
        if existing is not None:
            # 停用的管理员也算已有账号，不得绕过停用或改密。
            return False
        if db.scalar(select(User.id).where(User.username == account.username)) is not None:
            raise BootstrapError("用户名已被占用，未修改该账号。请选择其他用户名。")

        user = User(
            username=account.username,
            display_name=account.display_name,
            password_hash=hash_password(account.password.get_secret_value()),
            role_id=role.id,
            is_active=True,
        )
        db.add(user)
        db.flush()
        db.add(AuditLog(
            action="user.admin_bootstrapped",
            resource_type="user",
            resource_id=str(user.id),
            description="本地初始化首位管理员",
        ))
    return True


def read_password() -> str:
    password = os.environ.get("FLOWDESK_ADMIN_PASSWORD")
    if password is not None:
        return password
    if not sys.stdin.isatty():
        raise BootstrapError("请在交互终端运行，或通过进程环境注入 FLOWDESK_ADMIN_PASSWORD。")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        password = getpass("新管理员密码（12～128 个字符）")
        if password != getpass("再次输入密码"):
            raise BootstrapError("两次输入不一致，未创建账号。")
    return password


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="仅在尚无管理员时创建首位 ADMIN")
    parser.add_argument("--username", default=os.getenv("FLOWDESK_ADMIN_USERNAME"))
    parser.add_argument("--display-name", default="系统管理员")
    args = parser.parse_args(argv)
    if not args.username:
        parser.error("请提供 --username 或设置 FLOWDESK_ADMIN_USERNAME。")

    try:
        from app.db.session import SessionLocal, engine

        print(f"目标数据库 {engine.url.host}:{engine.url.port}/{engine.url.database}")
        account = InitialAdmin(username=args.username, display_name=args.display_name,
                               password=read_password())
        with SessionLocal() as db:
            created = bootstrap_admin(db, account)
    except BootstrapError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValidationError:
        # 不打印 Pydantic 原始输入，其中可能包含凭据。
        print("请核对数据库和 JWT 配置、用户名、昵称及密码长度（12～128 个字符，不能全为空白）。",
              file=sys.stderr)
        return 2
    except IntegrityError:
        print("数据库约束冲突，请检查账号是否已被占用及数据库结构。", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt, GetPassWarning, OSError, SQLAlchemyError, RuntimeError):
        print("初始化未能确认成功。请检查终端和数据库连接，核对账号后可安全重试。", file=sys.stderr)
        return 2
    print("已创建首位管理员。" if created else "已有管理员（包括停用账号），未做更改。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
