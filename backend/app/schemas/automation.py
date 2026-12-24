from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing import Annotated

ActionType = Literal["SET_PRIORITY", "NOTIFY_ADMIN"]
Priority = Literal["LOW", "NORMAL", "HIGH"]

class RuleConditions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["SUGGEST", "CLASSIFY", "AUTO"] | None = None
    category_id: int | None = Field(default=None, gt=0)
    priority: Priority | None = None

class AutomationRuleWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: str | None = Field(default=None, max_length=300)
    conditions: RuleConditions = Field(default_factory=RuleConditions)
    action_type: ActionType
    action_value: Priority | None = None
    priority: int = Field(default=100, ge=1, le=1000)
    is_enabled: bool = True

    @model_validator(mode="after")
    def validate_action(self):
        if self.conditions.strategy and self.action_type != "NOTIFY_ADMIN":
            raise ValueError("智能策略需要通知管理员")
        if self.action_type == "SET_PRIORITY" and self.action_value is None:
            raise ValueError("设置优先级动作必须指定目标优先级")
        if self.action_type == "SET_PRIORITY" and self.action_value == "LOW":
            raise ValueError("自动化动作只允许将工单优先级提升至普通或高")
        if self.action_type == "NOTIFY_ADMIN" and self.action_value is not None:
            raise ValueError("通知管理员动作不需要动作值")
        return self

class AutomationRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    trigger_event: str
    conditions: dict
    action_type: str
    action_value: str | None
    priority: int
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class RoutingTrial(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=5000)
    priority: Priority
    category_id: int = Field(gt=0)
    conditions: RuleConditions
