
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


# ============================================
# 1. 工单创建请求 Schema
# ============================================

class TicketCreate(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    title: str = Field(
        min_length=1,
        max_length=200,
    )

    description: str = Field(
        min_length=1,
    )

    priority: Literal[
        "LOW",
        "NORMAL",
        "HIGH",
    ] = "NORMAL"

    category_id: int = Field(
        strict=True,
        gt=0,
        le=18446744073709551615,
    )

    # ----------------------------------------
    # 标题和描述：去除首尾空格
    # ----------------------------------------

    @field_validator(
        "title",
        "description",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value):

        if isinstance(value, str):
            return value.strip()

        return value

    # ----------------------------------------
    # 优先级：统一转换为大写
    # ----------------------------------------

    @field_validator(
        "priority",
        mode="before",
    )
    @classmethod
    def normalize_priority(cls, value):

        if isinstance(value, str):
            return value.strip().upper()

        return value


# ============================================
# 2. 工单响应 Schema
# ============================================

class TicketRead(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int
    ticket_no: str

    title: str
    description: str

    priority: Literal[
        "LOW",
        "NORMAL",
        "HIGH",
    ]

    status: Literal[
        "OPEN",
        "ASSIGNED",
        "IN_PROGRESS",
        "RESOLVED",
        "CLOSED",
    ]

    creator_id: int
    assignee_id: int | None
    category_id: int

    deleted_at: datetime | None

    created_at: datetime
    updated_at: datetime
    # 详情及变更状态/负责人的响应提供版本。字符串避免 JS 精度损失。
    workflow_revision: str | None = None


# ============================================
# 3. 工单查询类型
# ============================================

TicketPriority = Literal[
    "LOW",
    "NORMAL",
    "HIGH",
]

TicketStatus = Literal[
    "OPEN",
    "ASSIGNED",
    "IN_PROGRESS",
    "RESOLVED",
    "CLOSED",
]


# ============================================
# 4. 工单分页响应 Schema
# ============================================

class TicketUrge(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=300)


class TicketOverview(TicketRead):
    urge_count: int = 0
    urge_retry_after: int = 0  # 服务器计算的剩余秒数


class TicketListResponse(BaseModel):

    items: list[TicketOverview]

    total: int

    page: int

    page_size: int

    total_pages: int



# ============================================
# 5. 工单修改请求 Schema
# ============================================

class TicketEditExpected(BaseModel):
    """编辑时读取的原始值，不做文本清理，以便与数据库精确比较。"""

    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    description: str | None = None
    priority: TicketPriority | None = None
    category_id: int | None = Field(default=None, strict=True, gt=0, le=18446744073709551615)


class TicketUpdate(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
    )

    description: str | None = Field(
        default=None,
        min_length=1,
    )

    priority: TicketPriority | None = None

    category_id: int | None = Field(
        default=None,
        strict=True,
        gt=0,
        le=18446744073709551615,
    )
    expected: TicketEditExpected | None = None

    # ----------------------------------------
    # 文本字段去除首尾空格
    # ----------------------------------------

    @field_validator(
        "title",
        "description",
        mode="before",
    )
    @classmethod
    def strip_text(cls, value):

        if isinstance(value, str):
            return value.strip()

        return value

    # ----------------------------------------
    # 优先级统一大写
    # ----------------------------------------

    @field_validator(
        "priority",
        mode="before",
    )
    @classmethod
    def normalize_priority(cls, value):

        if isinstance(value, str):
            return value.strip().upper()

        return value

    # ----------------------------------------
    # PATCH 数据完整性检查
    # ----------------------------------------

    @model_validator(mode="after")
    def validate_patch(self):

        # 不允许空请求
        fields = self.model_fields_set - {"expected"}
        if not fields:
            raise ValueError("At least one field must be provided")

        for field_name in fields:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")

        # 原值快照可选（兼容既有客户端）；一旦提供，必须覆盖且仅覆盖本次修改字段。
        if "expected" in self.model_fields_set:
            if self.expected is None or self.expected.model_fields_set != fields:
                raise ValueError("Expected values must match the fields being edited")
            if any(getattr(self.expected, name) is None for name in fields):
                raise ValueError("Expected values cannot be null")

        return self


# ============================================
# 6. 工单负责人分配请求 Schema
# ============================================

class TicketAssign(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    assignee_id: int = Field(
        strict=True,
        gt=0,
        le=18446744073709551615,
    )


# ============================================
# 7. 工单状态修改请求 Schema
# ============================================

class TicketStatusUpdate(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    status: TicketStatus
    expected_status: TicketStatus | None = None
    expected_assignee_id: int | None = Field(default=None, strict=True, gt=0, le=18446744073709551615)
    expected_workflow_revision: str | None = Field(default=None, strict=True, pattern=r"^(0|[1-9][0-9]{0,19})$")

    @model_validator(mode="after")
    def validate_expected_workflow(self):
        fields = {"expected_status", "expected_assignee_id"}
        if self.model_fields_set & fields:
            if not fields.issubset(self.model_fields_set) or self.expected_status is None:
                raise ValueError("expected_status and expected_assignee_id must be provided together")
        if "expected_workflow_revision" in self.model_fields_set:
            if (not fields.issubset(self.model_fields_set) or self.expected_workflow_revision is None
                    or int(self.expected_workflow_revision) > 18446744073709551615):
                raise ValueError("expected_workflow_revision requires the workflow snapshot")
        return self

    # ----------------------------------------
    # 状态统一转换为大写
    # ----------------------------------------

    @field_validator(
        "status",
        mode="before",
    )
    @classmethod
    def normalize_status(cls, value):

        if isinstance(value, str):
            return value.strip().upper()

        return value


class TicketReassign(BaseModel):
    """提交时必须携带管理员在确认页看到的负责人和工单状态。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    assignee_id: int = Field(strict=True, gt=0, le=18446744073709551615)
    expected_assignee_id: int = Field(strict=True, gt=0, le=18446744073709551615)
    expected_status: Literal["ASSIGNED", "IN_PROGRESS"]
    reason: str = Field(min_length=1, max_length=300)
    expected_workflow_revision: str | None = Field(default=None, strict=True, pattern=r"^(0|[1-9][0-9]{0,19})$")

    @model_validator(mode="after")
    def check_revision(self):
        if "expected_workflow_revision" in self.model_fields_set and (
            self.expected_workflow_revision is None or int(self.expected_workflow_revision) > 18446744073709551615
        ):
            raise ValueError("Invalid workflow revision")
        return self
