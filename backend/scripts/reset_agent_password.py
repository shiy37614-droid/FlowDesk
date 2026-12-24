
from getpass import getpass

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User


AGENT_ID = 9
AGENT_USERNAME = "flowdesk_agent_test"
MIN_PASSWORD_LENGTH = 12


def main():

    password = getpass(
        "请输入新的 AGENT 密码（至少12位）："
    )

    confirmation = getpass(
        "请再次输入新的 AGENT 密码："
    )

    if password != confirmation:
        raise SystemExit("两次输入的密码不一致。")

    if len(password) < MIN_PASSWORD_LENGTH or password.isspace():
        raise SystemExit("密码至少需要12个字符，且不能全部为空白。")

    with SessionLocal() as db:

        agent = db.scalar(
            select(User).where(
                User.id == AGENT_ID,
                User.username == AGENT_USERNAME,
            )
        )

        if agent is None:
            raise SystemExit("没有找到指定的 AGENT 账号。")

        role = agent.role

        role_code = (
            role.code.strip().upper()
            if role and isinstance(role.code, str)
            else None
        )

        if role_code != "AGENT":
            raise SystemExit("目标用户不是 AGENT，拒绝修改。")

        # 使用项目现有 Argon2id 方法
        agent.password_hash = hash_password(password)

        try:
            db.commit()

        except Exception:
            db.rollback()
            raise

    print("\nAGENT 密码重置成功！")
    print(f"用户 ID：{AGENT_ID}")
    print(f"用户名：{AGENT_USERNAME}")
    print("角色：AGENT")


if __name__ == "__main__":
    main()
