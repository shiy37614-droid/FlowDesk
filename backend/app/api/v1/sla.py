from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import User
from app.models.sla_policy import SLAPolicy
from app.services.audit_log_service import record_audit_event
from app.schemas.sla import (
    SLAOverviewResponse,
    SLAPolicyRead,
    SLAPolicyUpdate,
)
from app.services.sla_service import (
    SLAPolicyNotFoundError,
    UnsupportedSLARoleError,
    get_sla_overview,
    list_sla_policies,
    update_sla_policy,
)


router = APIRouter(prefix="/sla", tags=["SLA"])


@router.get(
    "/overview",
    response_model=SLAOverviewResponse,
    summary="获取当前用户可见工单的 SLA 预警",
)
def sla_overview_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> SLAOverviewResponse:
    try:
        return get_sla_overview(db=db, current_user=current_user)
    except UnsupportedSLARoleError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for SLA access",
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SLA query failed; verify that the SLA setup SQL has been applied",
        ) from exc


@router.get(
    "/policies",
    response_model=list[SLAPolicyRead],
    summary="管理员获取 SLA 策略",
)
def list_sla_policies_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
) -> list[SLAPolicyRead]:
    try:
        return list_sla_policies(db)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SLA policy query failed; verify that the SLA setup SQL has been applied",
        ) from exc


@router.put(
    "/policies/{priority}",
    response_model=SLAPolicyRead,
    summary="管理员更新指定优先级的 SLA 策略",
)
def update_sla_policy_endpoint(
    priority: Annotated[Literal["LOW", "NORMAL", "HIGH"], Path()],
    payload: SLAPolicyUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> SLAPolicyRead:
    try:
        policy_before = db.scalar(select(SLAPolicy).where(SLAPolicy.priority == priority))
        before = {
            "first_response_hours": policy_before.first_response_hours,
            "resolution_hours": policy_before.resolution_hours,
            "enabled": policy_before.enabled,
        } if policy_before is not None else {}
        updated_policy = update_sla_policy(
            db=db,
            priority=priority,
            payload=payload,
            current_user=current_user,
        )
        record_audit_event(
            db, actor=current_user, action="sla.policy_updated", resource_type="sla_policy",
            resource_id=priority, description="管理员更新 SLA 策略",
            details={
                "priority": priority,
                "before": before,
                "after": {
                    "first_response_hours": updated_policy.first_response_hours,
                    "resolution_hours": updated_policy.resolution_hours,
                    "enabled": updated_policy.enabled,
                },
            }, request=request,
        )
        return updated_policy
    except SLAPolicyNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SLA policy update failed",
        ) from exc
