from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


SLAPriority = Literal["LOW", "NORMAL", "HIGH"]
SLAStatus = Literal["PENDING", "MET", "BREACHED"]


class SLAPolicyUpdate(BaseModel):
    first_response_hours: int | None = Field(default=None, ge=1, le=8760)
    resolution_hours: int | None = Field(default=None, ge=1, le=8760)
    enabled: bool

    @model_validator(mode="after")
    def validate_enabled_targets(self):
        if self.enabled and (
            self.first_response_hours is None or self.resolution_hours is None
        ):
            raise ValueError(
                "Enabled SLA policies require both response and resolution targets"
            )
        return self


class SLAPolicyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    priority: SLAPriority
    first_response_hours: int | None
    resolution_hours: int | None
    enabled: bool
    updated_at: datetime


class SLATicketItem(BaseModel):
    ticket_id: int
    ticket_no: str
    title: str
    priority: SLAPriority
    status: Literal["OPEN", "ASSIGNED", "IN_PROGRESS"]
    assignee_name: str | None
    created_at: datetime
    first_response_at: datetime | None
    first_resolved_at: datetime | None
    response_deadline_at: datetime
    resolution_deadline_at: datetime
    response_status: SLAStatus
    resolution_status: SLAStatus


class SLAOverviewResponse(BaseModel):
    timezone: str = "UTC"
    enabled_policy_count: int = Field(ge=0)
    monitored_ticket_count: int = Field(ge=0)
    response_breached_count: int = Field(ge=0)
    resolution_breached_count: int = Field(ge=0)
    overdue_ticket_count: int = Field(ge=0)
    tickets: list[SLATicketItem]
