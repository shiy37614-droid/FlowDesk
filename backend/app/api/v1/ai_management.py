from datetime import datetime, timezone
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.config import settings
from app.db.session import get_db
from app.models import User
from app.schemas.ai_management import (
    AIBalanceResponse,
    AICockpitResponse,
    AIRoutingDetailList,
    AIOverviewResponse,
    AIUsageRecordList,
)
from app.services.ai_cockpit_service import (
    cockpit_csv,
    get_cockpit,
    get_routing_details,
)
from app.services.ai_management_service import get_ai_overview, get_ai_usage_records
from app.schemas.ai_guidance_details import AIGuidanceDetailList, GuidanceOutcome
from app.services.ai_guidance_details_service import get_guidance_details
router = APIRouter(prefix="/ai/admin", tags=["AI Management"])
DB = Annotated[Session, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_roles("ADMIN"))]
Period = Literal["today", "week", "month"]
RoutingOutcome = Literal[
    "assigned",
    "classified",
    "risk_review",
    "manual",
]

def _cockpit(db: Session, period: Period) -> AICockpitResponse:
    try:
        return get_cockpit(db, period)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "驾驶舱统计暂不可用，请检查数据库迁移") from exc


@router.get("/cockpit", response_model=AICockpitResponse, summary="AI 驾驶舱")
def ai_cockpit(db: DB, _admin: AdminUser, response: Response, period: Period = "week"):
    response.headers["Cache-Control"] = "no-store"
    return _cockpit(db, period)

@router.get(
    "/cockpit/routing/details",
    response_model=AIRoutingDetailList,
    summary="查询智能分流明细",
)
def ai_cockpit_routing_details(
    db: DB,
    _admin: AdminUser,
    response: Response,
    period: Period = Query(default="week"),
    outcome: RoutingOutcome | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
):
    response.headers["Cache-Control"] = "no-store"

    # 统一将带时区的时间转换为 UTC
    if start_at and start_at.tzinfo:
        start_at = start_at.astimezone(timezone.utc).replace(
            tzinfo=None
        )

    if end_at and end_at.tzinfo:
        end_at = end_at.astimezone(timezone.utc).replace(
            tzinfo=None
        )

    # 检查时间范围
    if start_at and end_at and start_at > end_at:
        raise HTTPException(
            status_code=422,
            detail="开始时间不能晚于结束时间",
        )

    try:
        return get_routing_details(
            db,
            period=period,
            outcome=outcome,
            page=page,
            page_size=page_size,
            start_at=start_at,
            end_at=end_at,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="智能分流明细暂不可用，请稍后重试",
        ) from exc


@router.get("/cockpit/export", summary="导出 AI 驾驶舱报告", response_class=Response)
def ai_cockpit_export(db: DB, _admin: AdminUser, period: Period = "week"):
    report = _cockpit(db, period)
    filename = f"flowdesk-ai-report-{period}-{report.end_at:%Y%m%d}.csv"
    return Response(cockpit_csv(report), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
    })



@router.get("/overview", response_model=AIOverviewResponse, summary="AI 用量与费用总览")
def ai_overview(
    db: DB,
    _admin: AdminUser,
    period: Literal["today", "week", "month"] = Query(default="week"),
):
    return get_ai_overview(db, period)


@router.get("/records", response_model=AIUsageRecordList, summary="AI API 调用记录")
def ai_usage_records(
    db: DB,
    _admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal["SUCCESS", "FAILED"] | None = None,
    model: str | None = Query(default=None, max_length=100),
    actor_user_id: int | None = Query(default=None, ge=1),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
):
    if start_at and start_at.tzinfo:
        start_at = start_at.astimezone(timezone.utc).replace(tzinfo=None)
    if end_at and end_at.tzinfo:
        end_at = end_at.astimezone(timezone.utc).replace(tzinfo=None)
    if start_at and end_at and start_at > end_at:
        raise HTTPException(status_code=422, detail="开始时间不能晚于结束时间")
    return get_ai_usage_records(
        db,
        page=page,
        page_size=page_size,
        status=status,
        model=model,
        actor_user_id=actor_user_id,
        start_at=start_at,
        end_at=end_at,
    )


@router.get("/balance", response_model=AIBalanceResponse, summary="查询 DeepSeek 账户余额")
def ai_provider_balance(_admin: AdminUser):
    api_key = settings.ai_api_key.get_secret_value().strip() if settings.ai_api_key else ""
    configured = bool(settings.ai_enabled and api_key)
    checked_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if not configured:
        return {
            "configured": False,
            "is_available": None,
            "balance_infos": [],
            "checked_at": checked_at,
            "message": "远程 AI 未启用或尚未配置 API Key。",
        }

    try:
        response = httpx.get(
            f"{settings.ai_api_base_url.rstrip('/')}/user/balance",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=settings.ai_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Invalid balance response")
        raw_balances = payload.get("balance_infos", [])
        balances = []
        for item in raw_balances:
            if not isinstance(item, dict):
                continue
            currency = item.get("currency")
            if currency not in {"CNY", "USD"}:
                continue
            balances.append({
                "currency": currency,
                "total_balance": str(item.get("total_balance", "0")),
                "granted_balance": str(item.get("granted_balance", "0")),
                "topped_up_balance": str(item.get("topped_up_balance", "0")),
            })
        return {
            "configured": True,
            "is_available": bool(payload.get("is_available", False)),
            "balance_infos": balances,
            "checked_at": checked_at,
            "message": "余额查询成功。",
        }
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        message = "DeepSeek 拒绝了余额查询请求，请检查 API Key 权限。" if code in {401, 403} else f"余额查询失败（HTTP {code}）。"
    except httpx.TimeoutException:
        message = "余额查询超时，请稍后重试。"
    except httpx.RequestError:
        message = "无法连接 DeepSeek，请检查网络和 API 地址。"
    except (ValueError, TypeError):
        message = "DeepSeek 返回了无法识别的余额数据。"

    raise HTTPException(status_code=502, detail=message)
@router.get(
    "/cockpit/guidance/details",
    response_model=AIGuidanceDetailList,
    summary="AI 驾驶舱工单建议明细",
)
def ai_cockpit_guidance_details(
    db: DB,
    _admin: AdminUser,
    response: Response,
    period: Period = "week",
    outcome: GuidanceOutcome | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
):
    response.headers["Cache-Control"] = "no-store"

    try:
        return get_guidance_details(
            db,
            period=period,
            outcome=outcome,
            page=page,
            page_size=page_size,
            start_at=start_at,
            end_at=end_at,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            503,
            "工单建议明细暂不可用，请检查数据库迁移",
        ) from exc