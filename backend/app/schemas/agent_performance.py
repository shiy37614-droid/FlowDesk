from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


AgentPerformancePeriod = Literal["today", "week", "month"]
AgentPerformanceScoreGrade = Literal["A", "B", "C", "D"]
AgentPerformanceScoreStatus = Literal["NO_DATA", "PROVISIONAL", "READY"]


class AgentPerformanceMetrics(BaseModel):
    """Agent metrics for the selected UTC event window."""

    assigned_tickets: int = Field(ge=0)
    active_tickets: int = Field(ge=0)

    first_response_tickets: int = Field(ge=0)
    average_first_response_minutes: float | None = Field(default=None, ge=0)

    first_resolved_tickets: int = Field(ge=0)
    average_first_resolution_hours: float | None = Field(default=None, ge=0)

    response_sla_evaluated_tickets: int = Field(ge=0)
    response_sla_met_tickets: int = Field(ge=0)
    response_sla_rate_percent: float | None = Field(default=None, ge=0, le=100)

    resolution_sla_evaluated_tickets: int = Field(ge=0)
    resolution_sla_met_tickets: int = Field(ge=0)
    resolution_sla_rate_percent: float | None = Field(default=None, ge=0, le=100)


class AgentPerformanceScoreComponent(BaseModel):
    key: str
    label: str
    weight_percent: int = Field(ge=0, le=100)
    score_percent: float | None = Field(default=None, ge=0, le=100)
    contribution_points: float | None = Field(default=None, ge=0, le=100)
    sample_count: int = Field(ge=0)


class AgentPerformanceScore(BaseModel):
    total_score: float | None = Field(default=None, ge=0, le=100)
    grade: AgentPerformanceScoreGrade | None = None
    status: AgentPerformanceScoreStatus
    sample_count: int = Field(ge=0)
    components: list[AgentPerformanceScoreComponent]


class AgentPerformanceItem(BaseModel):
    agent_id: int
    display_name: str
    metrics: AgentPerformanceMetrics
    score: AgentPerformanceScore


class AgentPerformanceSummary(AgentPerformanceMetrics):
    agent_count: int = Field(ge=0)


class AgentPerformanceScoreSummary(BaseModel):
    average_score: float | None = Field(default=None, ge=0, le=100)
    top_score: float | None = Field(default=None, ge=0, le=100)
    top_agent_id: int | None = None
    top_agent_name: str | None = None
    scored_agent_count: int = Field(ge=0)


class AgentPerformanceOverviewResponse(BaseModel):
    period: AgentPerformancePeriod
    timezone: str = "UTC"
    start_at: datetime
    end_at: datetime
    summary: AgentPerformanceSummary
    score_summary: AgentPerformanceScoreSummary
    agents: list[AgentPerformanceItem]


class MyAgentPerformanceResponse(BaseModel):
    period: AgentPerformancePeriod
    timezone: str = "UTC"
    start_at: datetime
    end_at: datetime
    agent: AgentPerformanceItem
