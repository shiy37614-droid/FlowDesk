from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


TicketPriority = Literal["LOW", "NORMAL", "HIGH"]
AIEngine = Literal["LOCAL_RULES", "REMOTE_AI", "LOCAL_FALLBACK"]


class TicketAssistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    current_category_id: int | None = Field(default=None, gt=0)


class KnowledgeRecommendation(BaseModel):
    id: int
    title: str
    summary: str
    category_name: str


class AnalysisUsage(BaseModel):
    record_id: int | None = None
    total_tokens: int | None = None


class TicketAssistResponse(BaseModel):
    usage_receipt: AnalysisUsage | None = None
    engine: AIEngine
    engine_message: str
    recommended_category_id: int | None
    recommended_category_name: str | None
    category_confidence: int = Field(ge=0, le=100)
    recommended_priority: TicketPriority
    priority_reason: str
    summary: str
    keywords: list[str]
    suggested_steps: list[str]
    knowledge_articles: list[KnowledgeRecommendation]
