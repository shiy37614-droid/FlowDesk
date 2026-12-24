from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.ticket import TicketPriority
from app.schemas.ticket_staff import StaffContext

ObjectID = Annotated[int, Field(strict=True, gt=0, le=18446744073709551615)]


class TicketSnapshot(StaffContext):
    ticket_id: ObjectID
    expected_priority: TicketPriority


class TicketBatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    items: list[TicketSnapshot] = Field(min_length=1, max_length=20)

    @field_validator("items")
    @classmethod
    def unique_ids(cls, items):
        if len({item.ticket_id for item in items}) != len(items):
            raise ValueError("请勿重复提交同一张工单。")
        return items


class BatchAssign(TicketBatch):
    assignee_id: ObjectID


class BatchPriority(TicketBatch):
    priority: TicketPriority
    reason: str = Field(min_length=1, max_length=300)


class BatchReceipt(BaseModel):
    batch_id: str
    count: int
