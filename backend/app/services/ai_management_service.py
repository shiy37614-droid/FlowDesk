from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AIUsageRecord


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _period_start(period: str, now: datetime) -> datetime:
    if period == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monday = now - timedelta(days=now.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


def _money(value: Any) -> float:
    if value is None:
        return 0.0
    return round(float(value), 8)


def _aggregate(db: Session, start_at: datetime, end_at: datetime) -> dict[str, Any]:
    statement = select(
        func.count(AIUsageRecord.id),
        func.coalesce(func.sum(case((AIUsageRecord.status == "SUCCESS", 1), else_=0)), 0),
        func.coalesce(func.sum(case((AIUsageRecord.status == "FAILED", 1), else_=0)), 0),
        func.coalesce(func.sum(case((AIUsageRecord.fallback_used.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(AIUsageRecord.input_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.cached_input_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.output_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
        func.coalesce(func.sum(AIUsageRecord.estimated_cost), 0),
        func.coalesce(func.sum(case((AIUsageRecord.usage_available.is_(True), 1), else_=0)), 0),
    ).where(
        AIUsageRecord.created_at >= start_at,
        AIUsageRecord.created_at < end_at,
    )
    row = db.execute(statement).one()
    calls, success, failed, fallback, input_tokens, cached_tokens, output_tokens, total_tokens, cost, usage_count = row
    calls = int(calls or 0)
    success = int(success or 0)
    return {
        "total_calls": calls,
        "success_calls": success,
        "failed_calls": int(failed or 0),
        "fallback_calls": int(fallback or 0),
        "success_rate_percent": round(success * 100 / calls, 1) if calls else 0.0,
        "input_tokens": int(input_tokens or 0),
        "cached_input_tokens": int(cached_tokens or 0),
        "output_tokens": int(output_tokens or 0),
        "total_tokens": int(total_tokens or 0),
        "estimated_cost": _money(cost),
        "usage_available_calls": int(usage_count or 0),
    }


def get_ai_overview(db: Session, period: str = "week") -> dict[str, Any]:
    now = _utc_now_naive()
    start_at = _period_start(period, now)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    summary = _aggregate(db, start_at, now + timedelta(microseconds=1))
    today = _aggregate(db, today_start, now + timedelta(microseconds=1))

    daily_rows = db.execute(
        select(
            func.date(AIUsageRecord.created_at),
            func.count(AIUsageRecord.id),
            func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.estimated_cost), 0),
        )
        .where(AIUsageRecord.created_at >= start_at, AIUsageRecord.created_at <= now)
        .group_by(func.date(AIUsageRecord.created_at))
        .order_by(func.date(AIUsageRecord.created_at))
    ).all()
    daily_trend = [
        {
            "date": day.isoformat() if hasattr(day, "isoformat") else str(day),
            "calls": int(calls or 0),
            "total_tokens": int(tokens or 0),
            "estimated_cost": _money(cost),
        }
        for day, calls, tokens, cost in daily_rows
    ]

    model_rows = db.execute(
        select(
            AIUsageRecord.model,
            func.count(AIUsageRecord.id),
            func.coalesce(func.sum(AIUsageRecord.total_tokens), 0),
            func.coalesce(func.sum(AIUsageRecord.estimated_cost), 0),
        )
        .where(AIUsageRecord.created_at >= start_at, AIUsageRecord.created_at <= now)
        .group_by(AIUsageRecord.model)
        .order_by(func.count(AIUsageRecord.id).desc())
    ).all()
    model_breakdown = [
        {
            "model": model,
            "calls": int(calls or 0),
            "total_tokens": int(tokens or 0),
            "estimated_cost": _money(cost),
        }
        for model, calls, tokens, cost in model_rows
    ]

    from urllib.parse import urlparse
    parsed = urlparse(settings.ai_api_base_url)
    return {
        "period": period,
        "timezone": "UTC",
        "start_at": start_at,
        "end_at": now,
        "provider": {
            "name": "DeepSeek" if "deepseek" in (parsed.hostname or "") else (parsed.hostname or "自定义模型服务"),
            "enabled": settings.ai_enabled,
            "configured": bool(settings.ai_enabled and settings.ai_api_key and settings.ai_api_key.get_secret_value().strip()),
            "model": settings.ai_model,
            "base_url": f"{parsed.scheme}://{parsed.hostname}" if parsed.scheme and parsed.hostname else "",
            "currency": settings.ai_price_currency.upper(),
            "pricing": {
                "input_price_per_million": float(settings.ai_input_price_per_million),
                "cached_input_price_per_million": float(settings.ai_cached_input_price_per_million),
                "output_price_per_million": float(settings.ai_output_price_per_million),
                "basis": "PEAK_RATE_ESTIMATE",
            },
        },
        "summary": summary,
        "today": today,
        "daily_trend": daily_trend,
        "model_breakdown": model_breakdown,
    }


def get_ai_usage_records(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    model: str | None = None,
    actor_user_id: int | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> dict[str, Any]:
    statement = select(AIUsageRecord)
    if status:
        statement = statement.where(AIUsageRecord.status == status)
    if model:
        statement = statement.where(AIUsageRecord.model == model)
    if actor_user_id:
        statement = statement.where(AIUsageRecord.actor_user_id == actor_user_id)
    if start_at:
        if start_at.tzinfo is not None:
            start_at = start_at.astimezone(timezone.utc).replace(tzinfo=None)
        statement = statement.where(AIUsageRecord.created_at >= start_at)
    if end_at:
        if end_at.tzinfo is not None:
            end_at = end_at.astimezone(timezone.utc).replace(tzinfo=None)
        statement = statement.where(AIUsageRecord.created_at <= end_at)

    total = int(db.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    rows = db.scalars(
        statement.order_by(AIUsageRecord.created_at.desc(), AIUsageRecord.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            {
                "id": item.id,
                "actor_user_id": item.actor_user_id,
                "actor_username": item.actor_username,
                "actor_role": item.actor_role,
                "provider": item.provider,
                "model": item.model,
                "request_type": item.request_type,
                "status": item.status,
                "fallback_used": item.fallback_used,
                "usage_available": item.usage_available,
                "input_tokens": item.input_tokens,
                "cached_input_tokens": item.cached_input_tokens,
                "output_tokens": item.output_tokens,
                "total_tokens": item.total_tokens,
                "duration_ms": item.duration_ms,
                "error_code": item.error_code,
                "currency": item.currency,
                "estimated_cost": _money(item.estimated_cost),
                "created_at": item.created_at,
            }
            for item in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }
