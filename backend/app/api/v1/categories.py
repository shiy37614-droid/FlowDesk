
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db

from app.models.user import User
from app.models.category import Category

from app.schemas.category import CategoryRead

from app.services.category_service import (
    list_categories as query_categories,
)


# ============================================
# FlowDesk Category Router
# ============================================

router = APIRouter(
    prefix="/categories",
    tags=["Categories"],
)


# ============================================
# 1. 查询工单分类
# ============================================

@router.get(
    "",
    response_model=list[CategoryRead],
    summary="查询工单分类",
)
def list_categories_endpoint(

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],

) -> list[Category]:

    """
    查询所有工单分类。

    1. 验证当前用户身份。
    2. 获取数据库 Session。
    3. 调用 Category Service。
    4. 返回分类列表。
    """

    try:

        return query_categories(
            db=db,
        )

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc
