
from datetime import datetime

from pydantic import BaseModel, ConfigDict


# ============================================
# 1. 工单分类响应 Schema
# ============================================

class CategoryRead(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int

    name: str

    description: str | None

    created_at: datetime
