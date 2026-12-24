from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.ticket import TicketPriority, TicketStatus


class StaffContext(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_assignee_id: int | None = Field(strict=True, gt=0, le=18446744073709551615)
    expected_status: TicketStatus


class NoteCreate(StaffContext):
    content: str = Field(min_length=1, max_length=2000)


class PriorityChange(StaffContext):
    expected_priority: TicketPriority
    priority: TicketPriority
    reason: str = Field(min_length=1, max_length=300)


class NoteRead(BaseModel):
    id: int
    author_id: int
    author: str
    content: str
    old_priority: TicketPriority | None
    new_priority: TicketPriority | None
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def utc(cls, value: datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class NotePage(BaseModel):
    items: list[NoteRead]
    next_before: int | None
