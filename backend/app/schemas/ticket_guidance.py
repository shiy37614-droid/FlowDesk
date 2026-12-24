from pydantic import Field, model_validator

from app.schemas.ai_agent import Id, Strict
from app.schemas.ai_assistant import TicketPriority


class GuidanceRequest(Strict):
    remote: bool = Field(False, strict=True)


class Suggestion(Strict):
    category_id: Id | None = None
    priority: TicketPriority | None = None
    expires: Id
    signature: str = Field(pattern=r"^[0-9a-f]{64}$")


class Adoption(Suggestion):
    confirmed: bool = Field(strict=True)

    @model_validator(mode="after")
    def explicit_approval(self):
        if not self.confirmed or not (self.category_id or self.priority):
            raise ValueError("请选择有效建议并确认")
        return self
