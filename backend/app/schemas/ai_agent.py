from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[int, Field(strict=True, gt=0, le=9007199254740991)]
Status = Literal["OPEN", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "CLOSED"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Strict):
    text: str = Field(min_length=1, max_length=300)
    remote: bool = Field(False, strict=True)


class Filters(Strict):
    scope: Literal["tickets", "knowledge"]
    keyword: str = Field("", max_length=300)
    status: Status | Literal["ACTIVE"] | None = None
    priority: Literal["LOW", "NORMAL", "HIGH"] | None = None
    period: Literal["today", "week"] | None = None


class Change(Strict):
    ticket_id: Id
    assignee_id: Id | None = None
    status: Literal["IN_PROGRESS", "RESOLVED", "CLOSED"] | None = None

    @model_validator(mode="after")
    def one_operation(self):
        if (self.assignee_id is None) == (self.status is None):
            raise ValueError("一次只能分配一人或变更一个状态")
        return self


class Approval(Strict):
    change: Change
    expires: Id
    signature: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: bool = Field(strict=True)

    @model_validator(mode="after")
    def explicit_confirmation(self):
        if not self.confirmed:
            raise ValueError("请明确确认操作")
        return self
