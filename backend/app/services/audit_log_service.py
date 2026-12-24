from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from fastapi import Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import AuditLog, User

logger = logging.getLogger(__name__)

_SENSITIVE_KEY_PARTS = (
    "password", "token", "secret", "authorization", "smtp", "credential",
    "content", "body", "message", "attachment_path", "file_path",
)


def _safe_value(value: Any, depth: int = 0) -> Any:
    if depth > 3:
        return "[nested]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, (list, tuple)):
        return [_safe_value(item, depth + 1) for item in value[:30]]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in list(value.items())[:40]:
            safe_key = str(key)[:80]
            if any(part in safe_key.lower() for part in _SENSITIVE_KEY_PARTS):
                continue
            cleaned[safe_key] = _safe_value(item, depth + 1)
        return cleaned
    return str(value)[:500]


def request_metadata(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    client_host = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return (client_host[:45] if client_host else None, user_agent[:1000] if user_agent else None)


def record_audit_event(
    db: Session,
    *,
    action: str,
    resource_type: str,
    description: str,
    actor: User | None = None,
    actor_username: str | None = None,
    resource_id: str | int | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog | None:
    """Persist a best-effort audit event without breaking the business operation.

    Call after the business transaction has succeeded. Secrets and message bodies
    are filtered before JSON is written. Audit failures are logged server-side.
    """
    ip_address, user_agent = request_metadata(request)
    actor_role = None
    if actor is not None:
        actor_username = actor.username
        actor_role = actor.role.code if actor.role is not None else None

    entry = AuditLog(
        actor_user_id=actor.id if actor is not None else None,
        actor_username=(actor_username[:50] if actor_username else None),
        actor_role=(actor_role[:30] if actor_role else None),
        action=action[:64],
        resource_type=resource_type[:32],
        resource_id=str(resource_id)[:64] if resource_id is not None else None,
        description=description[:255],
        details=_safe_value(details) if details is not None else None,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    try:
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            # Unit-test doubles and already-closed sessions may not expose rollback.
            pass
        logger.error("Could not persist audit event: %s (%s)", action, type(exc).__name__)
        return None


def query_audit_logs(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    actor_user_id: int | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    keyword: str | None = None,
) -> tuple[list[AuditLog], int]:
    conditions = []
    if actor_user_id is not None:
        conditions.append(AuditLog.actor_user_id == actor_user_id)
    if action:
        conditions.append(AuditLog.action == action)
    if resource_type:
        conditions.append(AuditLog.resource_type == resource_type)
    if start_at is not None:
        conditions.append(AuditLog.created_at >= start_at)
    if end_at is not None:
        conditions.append(AuditLog.created_at <= end_at)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        conditions.append(or_(
            AuditLog.actor_username.ilike(pattern),
            AuditLog.description.ilike(pattern),
            AuditLog.resource_id.ilike(pattern),
            AuditLog.action.ilike(pattern),
        ))

    count_statement = select(func.count(AuditLog.id))
    statement = select(AuditLog)
    if conditions:
        count_statement = count_statement.where(*conditions)
        statement = statement.where(*conditions)

    total = int(db.scalar(count_statement) or 0)
    rows = db.scalars(
        statement.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def export_audit_logs(
    db: Session,
    *,
    actor_user_id: int | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    keyword: str | None = None,
    limit: int = 10000,
) -> list[AuditLog]:
    # Reuse the same filters and ordering as the list endpoint.
    rows, _ = query_audit_logs(
        db,
        page=1,
        page_size=limit,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        start_at=start_at,
        end_at=end_at,
        keyword=keyword,
    )
    return rows
