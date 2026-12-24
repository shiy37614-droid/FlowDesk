from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.schemas.ai_agent import Filters, Id, Question, Strict


class Context(Strict):
    """Untrusted selection hints only. Always re-read records before displaying them."""
    filters: Filters
    ids: list[Id] = Field(default_factory=list, max_length=8)
    focus: Id | None = None
    single: bool = Field(False, strict=True)
    target_ids: list[Id] = Field(default_factory=list, max_length=8)
    target_numbers: list[Annotated[str, Field(pattern=r"^FD-[0-9]{8}-[0-9]{5}$")]] = Field(
        default_factory=list, max_length=8)
    category_id: Id | None = None

    @model_validator(mode="after")
    def check_selection(self):
        if self.focus is not None and self.focus not in self.ids:
            raise ValueError("选中项必须属于当前列表")
        if self.single and not self.focus:
            raise ValueError("缺少目标记录")
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("列表中不能有重复项")
        return self


class Exchange(Strict):
    question: str = Field(min_length=1, max_length=300)
    advice: str = Field("", max_length=1500)


class ChatQuestion(Question):
    context: Context | None = None
    history: list[Exchange] = Field(default_factory=list, max_length=3)
    resume: bool = Field(False, strict=True)


class ModelReply(Filters):
    intent: Literal["search", "refine", "advice"] = "search"
    advice: str = Field("", max_length=1500)
