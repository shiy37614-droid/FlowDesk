from datetime import date
from pydantic import BaseModel


class ReportPoint(BaseModel):
    day: date
    created: int = 0
    first_resolved: int = 0


class TicketReport(BaseModel):
    start: date
    end: date
    timezone: str = "UTC"
    total_created: int
    completed_now: int
    completion_rate_percent: float | None
    first_resolved: int
    average_first_resolution_hours: float | None
    status_counts: dict[str, int]
    priority_counts: dict[str, int]
    points: list[ReportPoint]
