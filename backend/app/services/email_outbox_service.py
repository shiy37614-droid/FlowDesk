from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import EmailOutbox
from app.core.config import settings
from app.services.email_service import (
    EmailDeliveryError,
    SMTPNotConfiguredError,
    send_email,
    smtp_configuration_status,
)

MAX_ATTEMPTS = 5


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_email_outbox_stats(db: Session) -> dict[str, int]:
    result: dict[str, int] = {}
    for state in ("PENDING", "SENT", "FAILED"):
        result[state.lower()] = int(
            db.scalar(
                select(func.count(EmailOutbox.id)).where(EmailOutbox.status == state)
            ) or 0
        )
    return result



def queue_ticket_event_email(
    db: Session,
    *,
    recipient,
    ticket_id: int,
    ticket_no: str,
    event_key: str,
    subject: str,
    message: str,
) -> bool:
    """Add an email to the outbox in the caller's current DB transaction."""
    recipient_email = getattr(recipient, "email", None)
    recipient_id = getattr(recipient, "id", None)
    if not recipient_email or not recipient_id:
        return False

    base_url = settings.frontend_base_url.rstrip("/")
    ticket_url = f"{base_url}/tickets/{ticket_id}"
    db.add(
        EmailOutbox(
            user_id=int(recipient_id),
            ticket_id=ticket_id,
            recipient_email=recipient_email,
            subject=f"[FlowDesk] {subject}",
            body_text=(
                f"{message}\n\n"
                f"工单编号：{ticket_no}\n"
                f"查看工单：{ticket_url}\n\n"
                "此邮件由 FlowDesk 自动发送，请勿直接回复。"
            ),
            event_key=f"{event_key}:email:user:{recipient_id}",
            status="PENDING",
            attempts=0,
        )
    )
    return True

def process_email_outbox(db: Session, batch_size: int = 25) -> dict[str, int | bool]:
    """Deliver due emails. Run a single worker instance per database."""
    if not smtp_configuration_status()["configured"]:
        stats = get_email_outbox_stats(db)
        return {
            "smtp_configured": False,
            "processed": 0,
            "sent": 0,
            "failed": 0,
            "pending": stats["pending"],
        }

    now = _utc_now_naive()
    rows = db.scalars(
        select(EmailOutbox)
        .where(
            EmailOutbox.status == "PENDING",
            EmailOutbox.next_attempt_at <= now,
        )
        .order_by(EmailOutbox.created_at.asc(), EmailOutbox.id.asc())
        .limit(batch_size)
    ).all()

    sent = 0
    failed = 0
    processed = 0

    for item in rows:
        processed += 1
        item.attempts += 1
        try:
            send_email(item.recipient_email, item.subject, item.body_text)
            item.status = "SENT"
            item.sent_at = _utc_now_naive()
            item.last_error = None
            sent += 1
        except (EmailDeliveryError, SMTPNotConfiguredError) as exc:
            item.last_error = str(exc)[:1000]
            if item.attempts >= MAX_ATTEMPTS:
                item.status = "FAILED"
                failed += 1
            else:
                item.status = "PENDING"
                delay_minutes = min(2 ** item.attempts, 60)
                item.next_attempt_at = _utc_now_naive() + timedelta(minutes=delay_minutes)
        db.commit()

    return {
        "smtp_configured": True,
        "processed": processed,
        "sent": sent,
        "failed": failed,
        "pending": get_email_outbox_stats(db)["pending"],
    }


def retry_failed_emails(db: Session) -> int:
    result = db.execute(
        update(EmailOutbox)
        .where(EmailOutbox.status == "FAILED")
        .values(
            status="PENDING",
            attempts=0,
            last_error=None,
            next_attempt_at=_utc_now_naive(),
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return max(int(result.rowcount or 0), 0)
