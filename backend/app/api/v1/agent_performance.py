from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.agent_performance import (
    AgentPerformanceOverviewResponse,
    AgentPerformancePeriod,
    MyAgentPerformanceResponse,
)
from app.services.agent_performance_service import (
    get_agent_performance_overview,
    get_my_agent_performance,
)


router = APIRouter(
    prefix="/agent-performance",
    tags=["Agent Performance"],
)


@router.get(
    "/overview",
    response_model=AgentPerformanceOverviewResponse,
    summary="管理员查看 Agent 绩效总览",
)
def agent_performance_overview_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    period: Annotated[
        AgentPerformancePeriod,
        Query(description="统计范围：today、week 或 month，按 UTC 计算"),
    ] = "week",
) -> AgentPerformanceOverviewResponse:
    try:
        return get_agent_performance_overview(db=db, period=period)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent performance query failed",
        ) from exc


@router.get(
    "/me",
    response_model=MyAgentPerformanceResponse,
    summary="Agent 查看自己的绩效",
)
def my_agent_performance_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("AGENT"))],
    period: Annotated[
        AgentPerformancePeriod,
        Query(description="统计范围：today、week 或 month，按 UTC 计算"),
    ] = "week",
) -> MyAgentPerformanceResponse:
    try:
        return get_my_agent_performance(
            db=db,
            current_user=current_user,
            period=period,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent performance query failed",
        ) from exc
