"""Run from backend with python -m scripts.check_schema. Metadata reads only."""
from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import Base
from app.models import GuidanceProposal


def check_schema(connection: Connection) -> list[str]:
    inspector = inspect(connection)
    existing = set(inspector.get_table_names())
    issues = []
    for name, table in sorted(Base.metadata.tables.items()):
        if name not in existing:
            issues.append(f"缺表 {name}")
            continue
        columns = {item["name"] for item in inspector.get_columns(name)}
        missing = sorted(set(table.columns.keys()) - columns)
        if missing:
            issues.append(f"{name} 缺列 {', '.join(missing)}")

    proposals = GuidanceProposal.__table__
    name = proposals.name
    if name in existing:
        pk = inspector.get_pk_constraint(name)["constrained_columns"]
        if pk != list(proposals.primary_key.columns.keys()):
            issues.append(f"{name} 主键应为 proposal_digest")
        indexes = {idx["name"]: idx for idx in inspector.get_indexes(name)}
        for expected in sorted(proposals.indexes, key=lambda idx: idx.name):
            actual = indexes.get(expected.name)
            if (
                actual is None
                or actual["column_names"] != list(expected.columns.keys())
                or actual["unique"]
            ):
                issues.append(f"{name} 缺少或需核对索引 {expected.name}")
    return issues


def main() -> int:
    try:
        from app.db.session import engine

        with engine.connect() as connection:
            issues = check_schema(connection)
    except (SQLAlchemyError, ValueError, RuntimeError) as exc:
        print(f"检查未完成（{type(exc).__name__}）。请核对本机环境配置、MySQL 连接和读取权限。")
        return 2

    if issues:
        for issue in issues:
            print(f"[待核对] {issue}")
        print("未修改数据库。请按 README 和 docs/ai-cockpit.md 核对迁移进度。")
        return 1
    print(f"[通过] {len(Base.metadata.tables)} 张业务表的必需列名齐全，AI 建议表主键和索引符合预期。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
