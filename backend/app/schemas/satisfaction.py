from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SatisfactionCreate(BaseModel):
    rating: int = Field(strict=True, ge=1, le=5)
    feedback: str | None = Field(default=None, max_length=2000)

    @field_validator("feedback", mode="before")
    @classmethod
    def normalize_feedback(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class SatisfactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    customer_id: int
    agent_id: int | None
    rating: int
    feedback: str | None
    created_at: datetime


class RatingDistributionItem(BaseModel):
    rating: int = Field(strict=True, ge=1, le=5)
    count: int = Field(ge=0)


class AgentSatisfactionRanking(BaseModel):
    agent_id: int
    display_name: str
    total_ratings: int = Field(ge=0)
    average_rating: float
    positive_rate_percent: float = Field(ge=0, le=100)


class SatisfactionOverviewRead(BaseModel):
    total_ratings: int = Field(ge=0)
    average_rating: float | None
    positive_rate_percent: float = Field(ge=0, le=100)
    rating_distribution: list[RatingDistributionItem]
    agent_rankings: list[AgentSatisfactionRanking] = Field(default_factory=list)


class SatisfactionRecordRead(BaseModel):
    id: int
    ticket_id: int
    ticket_no: str
    customer_id: int
    customer_display_name: str
    agent_id: int | None
    agent_display_name: str | None
    rating: int
    feedback: str | None
    created_at: datetime


class SatisfactionListResponse(BaseModel):
    items: list[SatisfactionRecordRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
