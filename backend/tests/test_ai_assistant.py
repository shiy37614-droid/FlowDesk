"""Offline ticket-assistant service tests using isolated SQLite data."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AIUsageRecord, Category, KnowledgeArticle
from app.schemas.ai_assistant import TicketAssistRequest
from app.services.ai_assistant_service import assist_ticket


@pytest.fixture(autouse=True)
def offline_ai(monkeypatch):
    from app.core.config import settings
    from decimal import Decimal
    monkeypatch.setattr(settings, "ai_enabled", False)
    monkeypatch.setattr(settings, "ai_api_key", None)
    monkeypatch.setattr(settings, "ai_input_price_per_million", Decimal("2"))
    monkeypatch.setattr(settings, "ai_cached_input_price_per_million", Decimal("0.04"))
    monkeypatch.setattr(settings, "ai_output_price_per_million", Decimal("8"))


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(text("INSERT INTO users (id) VALUES (1)"))
    Base.metadata.create_all(engine, tables=[Category.__table__, KnowledgeArticle.__table__, AIUsageRecord.__table__])
    with Session(engine, expire_on_commit=False) as db:
        network = Category(id=1, name="网络问题", description="网络连接、VPN、无线网络")
        account = Category(id=2, name="账号权限", description="登录、密码、访问权限")
        db.add_all([network, account])
        db.flush()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(KnowledgeArticle(
            category_id=1,
            title="VPN 网络连接排查指南",
            summary="处理 VPN 无法连接和办公网络中断问题",
            content="检查 VPN 客户端、网络连接和 DNS 配置。",
            status="PUBLISHED",
            created_by=1,
            updated_by=1,
            created_at=now,
            updated_at=now,
            category=network,
        ))
        db.commit()
        yield db
    engine.dispose()


def test_local_assistant_recommends_category_priority_and_knowledge(db_session):
    result = assist_ticket(db_session, TicketAssistRequest(
        title="VPN 网络连接中断",
        description="办公网络业务中断，多个用户无法连接 VPN。",
    ))
    assert result["engine"] == "LOCAL_RULES"
    assert result["recommended_category_id"] == 1
    assert result["recommended_category_name"] == "网络问题"
    assert result["recommended_priority"] == "HIGH"
    assert result["category_confidence"] > 0
    assert result["knowledge_articles"][0]["title"] == "VPN 网络连接排查指南"
    assert result["suggested_steps"]


def test_assistant_respects_current_category_when_no_match(db_session):
    result = assist_ticket(db_session, TicketAssistRequest(
        title="一个不常见的问题",
        description="这里没有明确的分类关键词。",
        current_category_id=2,
    ))
    assert result["recommended_category_id"] == 2
    assert result["category_confidence"] == 35
    assert result["recommended_priority"] == "NORMAL"


def test_low_priority_is_not_confused_with_normal(db_session):
    result = assist_ticket(db_session, TicketAssistRequest(
        title="功能建议",
        description="希望增加一个报表导出功能，不影响现有使用。",
    ))
    assert result["recommended_priority"] == "LOW"
    assert "建议" in result["priority_reason"]


def test_request_rejects_blank_and_extra_fields():
    with pytest.raises(ValueError):
        TicketAssistRequest(title=" ", description="有效描述")
    with pytest.raises(ValueError):
        TicketAssistRequest(title="标题", description="描述", unexpected=True)


def test_remote_provider_failure_falls_back_to_local_rules(db_session, monkeypatch):
    import httpx
    from pydantic import SecretStr
    from app.services import ai_assistant_service

    monkeypatch.setattr(ai_assistant_service.settings, "ai_enabled", True)
    monkeypatch.setattr(ai_assistant_service.settings, "ai_api_key", SecretStr("test-key"))

    def fail_request(*args, **kwargs):
        raise httpx.ConnectError("provider unavailable")

    monkeypatch.setattr(ai_assistant_service.httpx, "post", fail_request)
    result = assist_ticket(db_session, TicketAssistRequest(
        title="VPN 网络连接中断",
        description="办公网络业务中断，多个用户无法连接 VPN。",
    ))
    assert result["engine"] == "LOCAL_FALLBACK"
    assert result["recommended_category_name"] == "网络问题"
    assert result["recommended_priority"] == "HIGH"
    usage_record = db_session.scalar(select(AIUsageRecord))
    assert usage_record is not None
    assert usage_record.status == "FAILED"
    assert usage_record.fallback_used is True
    assert usage_record.error_code == "NETWORK_ERROR"


def test_configured_remote_provider_result_is_validated(db_session, monkeypatch):
    import json
    from pydantic import SecretStr
    from app.services import ai_assistant_service

    monkeypatch.setattr(ai_assistant_service.settings, "ai_enabled", True)
    monkeypatch.setattr(ai_assistant_service.settings, "ai_api_key", SecretStr("test-key"))
    monkeypatch.setattr(ai_assistant_service.settings, "ai_api_base_url", "https://api.deepseek.com")
    monkeypatch.setattr(ai_assistant_service.settings, "ai_model", "deepseek-flash")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "category_id": 1,
                "category_confidence": 88,
                "priority": "HIGH",
                "priority_reason": "多用户 VPN 连接中断。",
                "summary": "VPN 连接故障",
                "keywords": ["VPN", "网络"],
                "suggested_steps": ["检查 VPN 服务状态"],
            }, ensure_ascii=False)}}],
                "model": "deepseek-flash",
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                    "prompt_cache_hit_tokens": 20,
                    "prompt_cache_miss_tokens": 80,
                    "prompt_tokens_details": {"cached_tokens": 20},
                },
            }

    calls = []
    def fake_request(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    monkeypatch.setattr(ai_assistant_service.httpx, "post", fake_request)
    result = assist_ticket(db_session, TicketAssistRequest(
        title="VPN 网络连接中断",
        description="多个用户无法连接 VPN。",
    ))
    assert result["engine"] == "REMOTE_AI"
    usage_record = db_session.scalar(select(AIUsageRecord))
    assert usage_record is not None
    assert usage_record.status == "SUCCESS"
    assert usage_record.input_tokens == 100
    assert usage_record.cached_input_tokens == 20
    assert usage_record.output_tokens == 50
    assert usage_record.total_tokens == 150
    assert usage_record.usage_available is True
    assert float(usage_record.estimated_cost) == pytest.approx(0.0005608)
    assert result["recommended_category_id"] == 1
    assert result["recommended_priority"] == "HIGH"
    assert result["category_confidence"] == 88
    assert len(calls) == 1
    assert calls[0][0] == "https://api.deepseek.com/chat/completions"
    assert calls[0][1]["headers"]["Authorization"] == "Bearer test-key"
    assert calls[0][1]["json"]["model"] == "deepseek-flash"
    assert calls[0][1]["json"]["response_format"] == {"type": "json_object"}
    assert calls[0][1]["json"]["thinking"] == {"type": "disabled"}
    assert calls[0][1]["json"]["max_tokens"] == 1200


def test_remote_http_auth_error_returns_safe_configuration_hint(db_session, monkeypatch):
    import httpx
    from pydantic import SecretStr
    from app.services import ai_assistant_service

    monkeypatch.setattr(ai_assistant_service.settings, "ai_enabled", True)
    monkeypatch.setattr(ai_assistant_service.settings, "ai_api_key", SecretStr("test-key"))

    request = httpx.Request("POST", "https://api.deepseek.com/chat/completions")
    response = httpx.Response(401, request=request)

    class FakeResponse:
        def raise_for_status(self):
            raise httpx.HTTPStatusError("unauthorized", request=request, response=response)

    monkeypatch.setattr(ai_assistant_service.httpx, "post", lambda *args, **kwargs: FakeResponse())
    result = assist_ticket(db_session, TicketAssistRequest(
        title="VPN 网络连接中断",
        description="多个用户无法连接 VPN。",
    ))

    assert result["engine"] == "LOCAL_FALLBACK"
    assert "AI_API_KEY" in result["engine_message"]
    assert "test-key" not in result["engine_message"]
