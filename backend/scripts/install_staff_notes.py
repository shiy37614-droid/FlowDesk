"""Add only the private notes table to an existing FlowDesk database."""
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app.models import TicketStaffNote


def install(engine):
    table = TicketStaffNote.__table__
    with engine.begin() as conn:
        inspector = inspect(conn)
        if not all(inspector.has_table(name) for name in ("users", "tickets", "notifications", "audit_logs")):
            raise ValueError("未找到必要的 FlowDesk 业务表，请检查数据库配置。")
        existed = inspector.has_table(table.name)
        table.create(conn, checkfirst=True)
        actual = inspect(conn)
        missing = set(table.columns.keys()) - {col["name"] for col in actual.get_columns(table.name)}
        indexes = actual.get_indexes(table.name)
        if (missing or actual.get_pk_constraint(table.name)["constrained_columns"] != ["id"]
                or not any(i["column_names"] == ["ticket_id", "id"] for i in indexes)):
            raise ValueError("ticket_staff_notes 结构不符，请检查同名表。本脚本不会覆盖原表。")
    return existed


def main():
    try:
        from app.db.session import engine
        existed = install(engine)
    except ValueError as exc:
        print(f"[未完成] {exc}")
        return 1
    except (SQLAlchemyError, RuntimeError) as exc:
        print(f"[未完成] {type(exc).__name__}，请检查数据库配置和建表权限。")
        return 1
    print("[通过] ticket_staff_notes " + ("已存在，已核对结构。" if existed else "创建成功。"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
