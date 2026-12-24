from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.satisfaction import (
    SatisfactionCreate,
    SatisfactionListResponse,
    SatisfactionOverviewRead,
    SatisfactionRead,
    SatisfactionRecordRead,
)
from app.services.audit_log_service import record_audit_event
from app.services.satisfaction_service import (
    SatisfactionAlreadySubmittedError,
    SatisfactionForbiddenError,
    SatisfactionNotFoundError,
    SatisfactionTicketNotEligibleError,
    get_satisfaction_summary,
    get_ticket_satisfaction,
    list_satisfaction_records,
    submit_ticket_satisfaction,
)

router = APIRouter(prefix="/satisfaction", tags=["Customer Satisfaction"])


def _validate_date_range(start_at: datetime | None, end_at: datetime | None) -> None:
    if start_at and end_at and start_at > end_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_at must be earlier than or equal to end_at",
        )


def _csv_safe(value: object) -> object:
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@router.get(
    "/overview",
    response_model=SatisfactionOverviewRead,
    summary="管理员查看客户满意度总览",
)
def satisfaction_overview(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> dict:
    _validate_date_range(start_at, end_at)
    try:
        return get_satisfaction_summary(
            db,
            start_at=start_at,
            end_at=end_at,
            include_rankings=True,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Satisfaction summary unavailable") from exc


@router.get(
    "/me",
    response_model=SatisfactionOverviewRead,
    summary="Agent 查看自己的客户满意度",
)
def my_satisfaction(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("AGENT"))],
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> dict:
    _validate_date_range(start_at, end_at)
    try:
        return get_satisfaction_summary(
            db,
            agent_id=current_user.id,
            start_at=start_at,
            end_at=end_at,
            include_rankings=False,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Satisfaction summary unavailable") from exc


@router.get(
    "/export",
    response_class=Response,
    summary="管理员导出客户满意度 CSV",
)
def export_satisfaction(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    agent_id: Annotated[int | None, Query(gt=0)] = None,
    keyword: Annotated[str | None, Query(max_length=100)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> Response:
    _validate_date_range(start_at, end_at)
    try:
        rows, _ = list_satisfaction_records(
            db,
            rating=rating,
            agent_id=agent_id,
            keyword=keyword,
            start_at=start_at,
            end_at=end_at,
            limit=10000,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Satisfaction export failed") from exc

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow([
        "created_at_utc", "ticket_no", "customer", "agent",
        "rating", "feedback",
    ])
    for row in rows:
        created_at = row["created_at"]
        writer.writerow([
            f"{created_at.isoformat()}Z" if created_at else "",
            _csv_safe(row["ticket_no"]),
            _csv_safe(row["customer_display_name"]),
            _csv_safe(row["agent_display_name"] or ""),
            row["rating"],
            _csv_safe(row["feedback"] or ""),
        ])

    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="flowdesk_customer_satisfaction.csv"'},
    )


@router.get(
    "",
    response_model=SatisfactionListResponse,
    summary="管理员分页查看客户评价",
)
def list_satisfaction(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    agent_id: Annotated[int | None, Query(gt=0)] = None,
    keyword: Annotated[str | None, Query(max_length=100)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> SatisfactionListResponse:
    _validate_date_range(start_at, end_at)
    try:
        items, total = list_satisfaction_records(
            db,
            page=page,
            page_size=page_size,
            rating=rating,
            agent_id=agent_id,
            keyword=keyword,
            start_at=start_at,
            end_at=end_at,
        )
        return SatisfactionListResponse(
            items=[SatisfactionRecordRead.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Satisfaction records unavailable") from exc


@router.get(
    "/tickets/{ticket_id}",
    response_model=SatisfactionRead | None,
    summary="查询当前用户可访问工单的评价",
)
def read_ticket_satisfaction(
    ticket_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        return get_ticket_satisfaction(db, ticket_id=ticket_id, current_user=current_user)
    except SatisfactionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Ticket not found") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Satisfaction record unavailable") from exc


@router.post(
    "/tickets/{ticket_id}",
    response_model=SatisfactionRead,
    status_code=status.HTTP_201_CREATED,
    summary="工单创建人提交一次客户满意度评价",
)
def create_ticket_satisfaction(
    ticket_id: int,
    data: SatisfactionCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("USER"))],
    request: Request,
):
    try:
        record = submit_ticket_satisfaction(
            db,
            ticket_id=ticket_id,
            current_user=current_user,
            data=data,
        )
        # Never store the customer's free-text feedback in the audit log.
        record_audit_event(
            db,
            actor=current_user,
            action="satisfaction.submitted",
            resource_type="ticket_satisfaction",
            resource_id=record.id,
            description="用户提交工单满意度评价",
            details={"ticket_id": ticket_id, "rating": record.rating, "agent_id": record.agent_id},
            request=request,
        )
        return record
    except SatisfactionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Ticket not found") from exc
    except SatisfactionForbiddenError as exc:
        raise HTTPException(status_code=403, detail="Only the ticket creator can rate this ticket") from exc
    except SatisfactionTicketNotEligibleError as exc:
        raise HTTPException(status_code=409, detail="Only resolved or closed tickets can be rated") from exc
    except SatisfactionAlreadySubmittedError as exc:
        raise HTTPException(status_code=409, detail="This ticket has already been rated") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Could not save satisfaction rating") from exc
