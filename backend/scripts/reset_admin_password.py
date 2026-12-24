
from getpass import getpass

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User


ADMIN_ID = 8
ADMIN_USERNAME = "flowdesk_admin_test"
MIN_PASSWORD_LENGTH = 12


def validate_password(password: str, confirmation: str) -> None:
    if password != confirmation:
        raise ValueError("两次输入的密码不一致。")

    if len(password) < MIN_PASSWORD_LENGTH or password.isspace():
        raise ValueError("密码至少需要 12 个字符，且不能全部为空白。")


def reset_admin_password(db, password: str) -> None:

    # 只查找指定的原管理员
    user = db.scalar(
        select(User).where(
            User.id == ADMIN_ID,
            User.username == ADMIN_USERNAME,
        )
    )

    if user is None:
        raise LookupError("没有找到原管理员账号。")

    # 再次验证角色，避免误修改其他账号
    role = user.role

    role_code = (
        role.code.strip().upper()
        if role and isinstance(role.code, str)
        else None
    )

    if role_code != "ADMIN":
        raise PermissionError("目标账号不是 ADMIN，拒绝修改。")

    # 使用项目原有 Argon2id 加密
    user.password_hash = hash_password(password)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def main():

    password = getpass(
        "请输入新的管理员密码（至少12位）："
    )

    confirmation = getpass(
        "请再次输入新的管理员密码："
    )

    try:
        validate_password(password, confirmation)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    with SessionLocal() as db:

        try:
            reset_admin_password(db, password)

        except (LookupError, PermissionError) as exc:
            raise SystemExit(str(exc)) from exc

    print("管理员密码重置成功！")
    print("用户 ID：8")
    print("用户名：flowdesk_admin_test")
    print("角色：ADMIN")


if __name__ == "__main__":
    main()
