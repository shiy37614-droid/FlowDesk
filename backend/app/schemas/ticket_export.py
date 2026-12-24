from datetime import timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.ticket import TicketPriority, TicketStatus

ExportField = Literal[
    "ticket_no", "title", "description", "status", "priority", "category",
    "creator", "assignee", "created_at", "updated_at",
]


class TicketExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[ExportField] = Field(min_length=1, max_length=10)
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category_id: int | None = Field(default=None, gt=0, le=18446744073709551615)
    keyword: str | None = Field(default=None, max_length=200)
    created_from: AwareDatetime | None = None
    created_before: AwareDatetime | None = None
    urged: bool | None = None
    assignee_id: int | None = Field(default=None, gt=0, le=18446744073709551615)
    unassigned: bool = False
    sort: Literal["newest", "oldest", "priority"] = "newest"

    @model_validator(mode="after")
    def validate_filters(self):
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("导出字段不能重复。")
        for key in ("created_from", "created_before"):
            value = getattr(self, key)
            if value is not None:
                try:
                    bound = value.astimezone(timezone.utc)
                except OverflowError as exc:
                    raise ValueError("日期超出支持范围。") from exc
                if bound.year < 1000:
                    raise ValueError("日期超出支持范围。")
        if self.created_from and self.created_before and self.created_from >= self.created_before:
            raise ValueError("创建时间范围无效。")
        if self.unassigned and self.assignee_id is not None:
            raise ValueError("不能同时筛选指定负责人和未分配工单。")
        return self
