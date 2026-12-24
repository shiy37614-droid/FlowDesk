from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Notification


class NotificationNotFoundError(Exception):
    """The notification does not exist for the current user."""


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_unread_notification_count(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )


def list_notifications(
    db: Session,
    user_id: int,
    page: int,
    page_size: int,
) -> tuple[list[Notification], int, int]:
    conditions = [Notification.user_id == user_id]

    total = int(
        db.scalar(
            select(func.count(Notification.id)).where(*conditions)
        )
        or 0
    )
    unread_count = get_unread_notification_count(db, user_id)

    items = db.scalars(
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return list(items), total, unread_count


def mark_notification_read(
    db: Session,
    user_id: int,
    notification_id: int,
) -> Notification:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )

    if notification is None:
        raise NotificationNotFoundError("Notification not found")

    if not notification.is_read:
        notification.is_read = True
        notification.read_at = _utc_now_naive()
        db.commit()
        db.refresh(notification)

    return notification


def mark_all_notifications_read(db: Session, user_id: int) -> int:
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(
            is_read=True,
            read_at=_utc_now_naive(),
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return max(int(result.rowcount or 0), 0)
