from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# ============================================
# Dashboard summary schemas
# ============================================

class DashboardStatusCounts(BaseModel):
    open: int = Field(ge=0)
    assigned: int = Field(ge=0)
    in_progress: int = Field(ge=0)
    resolved: int = Field(ge=0)
    closed: int = Field(ge=0)


class DashboardPriorityCounts(BaseModel):
    low: int = Field(ge=0)
    normal: int = Field(ge=0)
    high: int = Field(ge=0)


class DashboardSummaryResponse(BaseModel):
    total_tickets: int = Field(ge=0)
    status_counts: DashboardStatusCounts
    priority_counts: DashboardPriorityCounts


# ============================================
# Dashboard trend schemas
# ============================================

DashboardPeriod = Literal["today", "week", "month"]


class DashboardTrendPoint(BaseModel):
    bucket_start: datetime
    label: str
    created_count: int = Field(ge=0)
    resolved_count: int = Field(ge=0)


class DashboardTrendResponse(BaseModel):
    period: DashboardPeriod
    timezone: str = "UTC"
    start_at: datetime
    end_at: datetime
    total_created: int = Field(ge=0)
    total_resolved: int = Field(ge=0)
    points: list[DashboardTrendPoint]


# ============================================
# Dashboard operational analytics schemas
# ============================================

class DashboardEfficiencyMetrics(BaseModel):
    total_tickets: int = Field(ge=0)
    completed_tickets: int = Field(ge=0)
    resolution_rate_percent: float = Field(ge=0, le=100)
    first_resolved_tickets: int = Field(ge=0)
    average_first_resolution_hours: float | None = Field(default=None, ge=0)


class DashboardBacklogMetrics(BaseModel):
    total_backlog: int = Field(ge=0)
    open_count: int = Field(ge=0)
    assigned_count: int = Field(ge=0)
    in_progress_count: int = Field(ge=0)
    under_24_hours: int = Field(ge=0)
    from_24_to_72_hours: int = Field(ge=0)
    over_72_hours: int = Field(ge=0)
    oldest_ticket_hours: float | None = Field(default=None, ge=0)


class DashboardAgentWorkload(BaseModel):
    agent_id: int
    display_name: str
    assigned_tickets: int = Field(ge=0)
    active_tickets: int = Field(ge=0)
    completed_tickets: int = Field(ge=0)
    resolved_tickets: int = Field(ge=0)


class DashboardAnalyticsResponse(BaseModel):
    efficiency: DashboardEfficiencyMetrics
    backlog: DashboardBacklogMetrics
    agent_workload: list[DashboardAgentWorkload]
