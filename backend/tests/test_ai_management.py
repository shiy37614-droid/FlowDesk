from datetime import datetime, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AIUsageRecord
from app.services.ai_management_service import get_ai_overview, get_ai_usage_records


def test_ai_usage_overview_and_records():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
    Base.metadata.create_all(engine, tables=[AIUsageRecord.__table__])

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with Session(engine, expire_on_commit=False) as db:
        db.add_all([
            AIUsageRecord(
                provider="DeepSeek",
                model="deepseek-flash",
                request_type="TICKET_ASSIST",
                status="SUCCESS",
                fallback_used=False,
                usage_available=True,
                input_tokens=1000,
                cached_input_tokens=200,
                output_tokens=500,
                total_tokens=1500,
                duration_ms=800,
                currency="CNY",
                input_price_per_million=2,
                cached_input_price_per_million=0.04,
                output_price_per_million=8,
                estimated_cost=0.005608,
                created_at=now,
            ),
            AIUsageRecord(
                provider="DeepSeek",
                model="deepseek-flash",
                request_type="TICKET_ASSIST",
                status="FAILED",
                fallback_used=True,
                usage_available=False,
                input_tokens=0,
                cached_input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                duration_ms=100,
                error_code="HTTP_429",
                currency="CNY",
                input_price_per_million=2,
                cached_input_price_per_million=0.04,
                output_price_per_million=8,
                estimated_cost=0,
                created_at=now,
            ),
        ])
        db.commit()

        overview = get_ai_overview(db, "month")
        assert overview["summary"]["total_calls"] == 2
        assert overview["summary"]["success_calls"] == 1
        assert overview["summary"]["failed_calls"] == 1
        assert overview["summary"]["fallback_calls"] == 1
        assert overview["summary"]["total_tokens"] == 1500
        assert overview["summary"]["usage_available_calls"] == 1
        assert overview["summary"]["estimated_cost"] == 0.005608
        assert overview["model_breakdown"][0]["model"] == "deepseek-flash"

        records = get_ai_usage_records(db, page=1, page_size=10, status="FAILED")
        assert records["total"] == 1
        assert records["items"][0]["error_code"] == "HTTP_429"

    engine.dispose()
