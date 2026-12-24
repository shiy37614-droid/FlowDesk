from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.services.audit_log_service import record_audit_event
from app.models import User
from app.schemas.notification import (
    MarkAllNotificationsReadResponse,
    NotificationListResponse,
    NotificationRead,
    SLAMonitorRunResponse,
    UnreadNotificationCountResponse,
    EmailStatusResponse,
    EmailTestRequest,
    EmailTestResponse,
    EmailRetryResponse,
)
from app.services.notification_service import (
    NotificationNotFoundError,
    get_unread_notification_count,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)
from app.services.sla_notification_service import generate_sla_notifications
from app.services.email_service import (
    EmailDeliveryError,
    SMTPNotConfiguredError,
    send_email,
    smtp_configuration_status,
)
from app.services.email_outbox_service import (
    get_email_outbox_stats,
    retry_failed_emails,
)


router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "",
    response_model=NotificationListResponse,
    summary="获取当前用户的站内通知",
)
def list_notifications_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> NotificationListResponse:
    try:
        items, total, unread_count = list_notifications(
            db=db,
            user_id=current_user.id,
            page=page,
            page_size=page_size,
        )
        total_pages = (total + page_size - 1) // page_size
        return NotificationListResponse(
            items=[NotificationRead.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            unread_count=unread_count,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification query failed",
        ) from exc


@router.get(
    "/unread-count",
    response_model=UnreadNotificationCountResponse,
    summary="获取当前用户未读通知数量",
)
def unread_notification_count_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> UnreadNotificationCountResponse:
    try:
        return UnreadNotificationCountResponse(
            unread_count=get_unread_notification_count(db, current_user.id)
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unread notification count query failed",
        ) from exc


@router.post(
    "/read-all",
    response_model=MarkAllNotificationsReadResponse,
    summary="将当前用户全部通知标记为已读",
)
def mark_all_notifications_read_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> MarkAllNotificationsReadResponse:
    try:
        return MarkAllNotificationsReadResponse(
            updated_count=mark_all_notifications_read(db, current_user.id)
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mark-all-read operation failed",
        ) from exc


@router.post(
    "/sla/scan",
    response_model=SLAMonitorRunResponse,
    summary="管理员手动执行一次 SLA 通知扫描",
)
def run_sla_notification_scan_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> SLAMonitorRunResponse:
    try:
        result = SLAMonitorRunResponse(**generate_sla_notifications(db))
        record_audit_event(
            db, actor=current_user, action="sla.scan_triggered", resource_type="sla_monitor",
            description="管理员手动执行 SLA 扫描",
            details={
                "evaluated_tickets": result.evaluated_tickets,
                "candidate_events": result.candidate_events,
                "created_notifications": result.created_notifications,
                "emails_queued": result.emails_queued,
            }, request=request,
        )
        return result
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SLA notification scan failed",
        ) from exc


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationRead,
    summary="将一条通知标记为已读",
)
def mark_notification_read_endpoint(
    notification_id: Annotated[int, Path(gt=0)],
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> NotificationRead:
    try:
        notification = mark_notification_read(
            db=db,
            user_id=current_user.id,
            notification_id=notification_id,
        )
        return NotificationRead.model_validate(notification)
    except NotificationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mark notification as read failed",
        ) from exc


@router.get(
    "/email/status",
    response_model=EmailStatusResponse,
    summary="管理员查看邮件发送配置和队列状态",
)
def email_status_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
) -> EmailStatusResponse:
    smtp = smtp_configuration_status()
    stats = get_email_outbox_stats(db)
    return EmailStatusResponse(
        enabled=bool(smtp["enabled"]),
        configured=bool(smtp["configured"]),
        sender=smtp["sender"],
        pending_count=stats["pending"],
        sent_count=stats["sent"],
        failed_count=stats["failed"],
    )


@router.post(
    "/email/test",
    response_model=EmailTestResponse,
    summary="管理员发送一封 SMTP 测试邮件",
)
def send_test_email_endpoint(
    payload: EmailTestRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> EmailTestResponse:
    try:
        send_email(
            recipient=payload.recipient,
            subject="[FlowDesk] SMTP 配置测试",
            body_text=(
                "这是一封 FlowDesk SMTP 测试邮件。\n\n"
                "如果你收到这封邮件，说明 SMTP 配置可以正常发送邮件。"
            ),
        )
        record_audit_event(
            db, actor=current_user, action="email.test_sent", resource_type="email",
            description="管理员发送 SMTP 测试邮件",
            details={"recipient_domain": payload.recipient.rsplit("@", 1)[-1]}, request=request,
        )
        return EmailTestResponse(
            sent=True,
            recipient=payload.recipient,
            message="测试邮件已交给 SMTP 服务器发送",
        )
    except SMTPNotConfiguredError as exc:
        record_audit_event(
            db, actor=current_user, action="email.test_failed", resource_type="email",
            description="SMTP 测试邮件发送失败",
            details={"reason": "smtp_not_configured"}, request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SMTP 尚未启用或配置不完整，请检查 backend/.env",
        ) from exc
    except EmailDeliveryError as exc:
        record_audit_event(
            db, actor=current_user, action="email.test_failed", resource_type="email",
            description="SMTP 测试邮件发送失败",
            details={"reason": "delivery_failed", "recipient_domain": payload.recipient.rsplit("@", 1)[-1]},
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="SMTP 测试邮件发送失败，请检查 SMTP 主机、端口和凭据",
        ) from exc


@router.post(
    "/email/retry-failed",
    response_model=EmailRetryResponse,
    summary="管理员重新排队发送失败的邮件",
)
def retry_failed_emails_endpoint(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> EmailRetryResponse:
    try:
        result = EmailRetryResponse(requeued_count=retry_failed_emails(db))
        record_audit_event(
            db, actor=current_user, action="email.failed_requeued", resource_type="email_outbox",
            description="管理员重新排队发送失败的邮件",
            details={"requeued_count": result.requeued_count}, request=request,
        )
        return result
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not requeue failed emails",
        ) from exc
