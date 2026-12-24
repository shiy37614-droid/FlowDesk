from datetime import date
from typing import Annotated

from app.schemas.ticket_report import TicketReport
from app.services.ticket_report import get_ticket_report

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.dashboard import (
    DashboardAnalyticsResponse,
    DashboardPeriod,
    DashboardSummaryResponse,
    DashboardTrendResponse,
)
from app.services.dashboard_service import (
    UnsupportedDashboardRoleError,
    get_dashboard_analytics,
    get_dashboard_summary,
    get_dashboard_trends,
)


router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"],
)


@router.get(
    "/summary",
    response_model=DashboardSummaryResponse,
    summary="获取仪表盘统计数据",
)
def dashboard_summary_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> DashboardSummaryResponse:
    try:
        return get_dashboard_summary(
            db=db,
            current_user=current_user,
        )
    except UnsupportedDashboardRoleError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for dashboard access",
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dashboard database query failed",
        ) from exc


@router.get(
    "/trends",
    response_model=DashboardTrendResponse,
    summary="获取工单创建与解决趋势",
)
def dashboard_trends_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    period: Annotated[
        DashboardPeriod,
        Query(description="统计范围：today、week 或 month"),
    ] = "week",
) -> DashboardTrendResponse:
    try:
        return get_dashboard_trends(
            db=db,
            current_user=current_user,
            period=period,
        )
    except UnsupportedDashboardRoleError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for dashboard access",
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dashboard trend query failed",
        ) from exc


@router.get(
    "/analytics",
    response_model=DashboardAnalyticsResponse,
    summary="获取工单解决效率、积压和 Agent 工作量分析",
)
def dashboard_analytics_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> DashboardAnalyticsResponse:
    try:
        return get_dashboard_analytics(
            db=db,
            current_user=current_user,
        )
    except UnsupportedDashboardRoleError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for dashboard access",
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dashboard analytics query failed",
        ) from exc


@router.get("/report", response_model=TicketReport, summary="按自定义日期范围查询工单报表")
def dashboard_report_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    start: date,
    end: date,
) -> TicketReport:
    if start.year < 1000 or end == date.max or end < start or (end - start).days >= 366:
        raise HTTPException(422, "日期范围无效；最多统计连续 366 天。")
    try:
        return get_ticket_report(db, current_user, start, end)
    except UnsupportedDashboardRoleError as exc:
        raise HTTPException(403, "没有报表访问权限。") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, "报表查询失败，请稍后重试。") from exc
