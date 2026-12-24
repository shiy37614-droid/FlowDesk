from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.knowledge import CaptureStats


class AIProviderInfo(BaseModel):
    name: str
    enabled: bool
    configured: bool
    model: str
    base_url: str
    currency: str
    pricing: dict[str, float | str]


class AIUsageSummary(BaseModel):
    total_calls: int
    success_calls: int
    failed_calls: int
    fallback_calls: int
    success_rate_percent: float
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost: float
    usage_available_calls: int


class AIDailyPoint(BaseModel):
    date: str
    calls: int
    total_tokens: int
    estimated_cost: float


class AIModelBreakdown(BaseModel):
    model: str
    calls: int
    total_tokens: int
    estimated_cost: float


class AIOverviewResponse(BaseModel):
    period: Literal["today", "week", "month"]
    timezone: str
    start_at: datetime
    end_at: datetime
    provider: AIProviderInfo
    summary: AIUsageSummary
    today: AIUsageSummary
    daily_trend: list[AIDailyPoint]
    model_breakdown: list[AIModelBreakdown]


class AIUsageRecordRead(BaseModel):
    id: int
    actor_user_id: int | None
    actor_username: str | None
    actor_role: str | None
    provider: str
    model: str
    request_type: str
    status: Literal["SUCCESS", "FAILED"]
    fallback_used: bool
    usage_available: bool
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    total_tokens: int
    duration_ms: int | None
    error_code: str | None
    currency: str
    estimated_cost: float
    created_at: datetime


class AIUsageRecordList(BaseModel):
    items: list[AIUsageRecordRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class AIBalanceInfo(BaseModel):
    currency: str
    total_balance: str
    granted_balance: str
    topped_up_balance: str


class AIBalanceResponse(BaseModel):
    configured: bool
    is_available: bool | None = None
    balance_infos: list[AIBalanceInfo] = Field(default_factory=list)
    checked_at: datetime | None = None
    message: str


class AIGuidanceStats(BaseModel):
    proposed: int
    adopted: int
    adoption: float | None


class AIRoutingStats(BaseModel):
    matched: int
    classified: int
    assigned: int
    risk_review: int
    manual: int


class AICockpitUsage(BaseModel):
    total_calls: int
    success_calls: int
    failed_calls: int
    fallback_calls: int
    total_tokens: int
    usage_available_calls: int


class AICurrencyCost(BaseModel):
    currency: str
    estimated_cost: float


class AICockpitResponse(BaseModel):
    period: Literal["today", "week", "month"]
    start_at: datetime
    end_at: datetime
    timezone: Literal["UTC"]
    guidance: AIGuidanceStats
    knowledge: CaptureStats
    routing: AIRoutingStats
    usage: AICockpitUsage
    costs: list[AICurrencyCost]


class AIRoutingDetailRead(BaseModel):
    audit_id: int
    ticket_id: int | None
    ticket_no: str | None
    ticket_title: str | None

    strategy: str | None
    risk: bool
    outcome: Literal[
        "assigned",
        "classified",
        "risk_review",
        "manual",
    ]

    rule_id: int | None
    recommended_category_id: int | None
    recommended_category_name: str | None

    assignee_id: int | None
    assignee_name: str | None

    changes: dict[str, object] = Field(default_factory=dict)
    reason: str
    created_at: datetime


class AIRoutingDetailList(BaseModel):
    items: list[AIRoutingDetailRead]
    total: int
    page: int
    page_size: int
    total_pages: int
    start_at: datetime
    end_at: datetime

