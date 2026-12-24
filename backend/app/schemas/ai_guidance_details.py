"""Response contracts for AI cockpit guidance drill-down."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


GuidanceOutcome = Literal["adopted", "unadopted"]
GuidanceValues = dict[str, int | str]


class AIGuidanceDetailRead(BaseModel):
    ticket_id: int | None
    ticket_no: str | None
    ticket_title: str | None
    generated_by_id: int | None
    generated_by_name: str | None
    previous_values: GuidanceValues | None
    suggested_changes: GuidanceValues | None
    previous_category_name: str | None
    suggested_category_name: str | None
    created_at: datetime
    expires_at: datetime | None
    adopted_at: datetime | None
    adopted_by_id: int | None
    adopted_by_name: str | None
    outcome: GuidanceOutcome
    expired: bool | None
    legacy: bool


class AIGuidanceDetailList(BaseModel):
    items: list[AIGuidanceDetailRead]
    total: int
    page: int
    page_size: int
    total_pages: int
    start_at: datetime
    end_at: datetime
