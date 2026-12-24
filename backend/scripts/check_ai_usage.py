"""Read-only FlowDesk usage check. Never calls the AI provider."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    try:
        from sqlalchemy import inspect
        from app.core.config import settings
        from app.db.session import SessionLocal
        from app.models import AIUsageRecord
        from app.services.ai_management_service import get_ai_overview, get_ai_usage_records
    except Exception:
        print("无法加载配置。请检查 backend/.env 和 Python 依赖。")
        return 1

    print("只读检查，不发送模型请求。")
    print("数据库名", settings.mysql_database)
    enabled = settings.ai_enabled and settings.ai_api_key and settings.ai_api_key.get_secret_value().strip()
    print("远程模型配置", "已启用且密钥非空（未验证）" if enabled else "未启用或密钥为空")
    try:
        with SessionLocal() as session:
            schema = inspect(session.connection())
            if not schema.has_table("ai_usage_records"):
                print("缺少 ai_usage_records 表，请核对数据库并运行 20261217_create_ai_usage_records.sql。")
                return 2
            actual = {column["name"] for column in schema.get_columns("ai_usage_records")}
            missing = set(AIUsageRecord.__table__.columns.keys()) - actual
            if missing:
                print("表结构不完整，缺少字段", ", ".join(sorted(missing)))
                return 2
            records = get_ai_usage_records(session, page_size=1)
            overview = get_ai_overview(session, "week")
            print("全部调用", records["total"], "本周（UTC）", overview["summary"]["total_calls"])
            if records["items"]:
                item = records["items"][0]
                print("最新记录", f"#{item['id']}", item["created_at"], "UTC", item["status"],
                      item["error_code"] or "", item["total_tokens"] if item["usage_available"] else "未返回用量", "Token")
            else:
                print("表可读取，暂无记录。余额查询和纯本地分析不计入调用。")
        return 0
    except Exception:
        print("读取失败。请核对 MySQL 服务、数据库名称、表结构和读取权限。")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
