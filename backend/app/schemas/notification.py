from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int | None
    notification_type: str
    title: str
    message: str
    link_url: str | None
    is_read: bool
    created_at: datetime
    read_at: datetime | None


class NotificationListResponse(BaseModel):
    items: list[NotificationRead]
    total: int
    page: int
    page_size: int
    total_pages: int
    unread_count: int


class UnreadNotificationCountResponse(BaseModel):
    unread_count: int


class MarkAllNotificationsReadResponse(BaseModel):
    updated_count: int


class SLAMonitorRunResponse(BaseModel):
    evaluated_tickets: int
    candidate_events: int
    created_notifications: int
    emails_queued: int = 0


class EmailStatusResponse(BaseModel):
    enabled: bool
    configured: bool
    sender: str | None
    pending_count: int
    sent_count: int
    failed_count: int


class EmailTestRequest(BaseModel):
    recipient: str = Field(min_length=3, max_length=254)

    @field_validator("recipient", mode="before")
    @classmethod
    def normalize_recipient(cls, value):
        import re

        if not isinstance(value, str):
            raise ValueError("Recipient must be an email address")
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Invalid email address")
        return value


class EmailTestResponse(BaseModel):
    sent: bool
    recipient: str
    message: str


class EmailRetryResponse(BaseModel):
    requeued_count: int
