
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category


# ============================================
# 1. 查询工单分类
# ============================================

def list_categories(
    db: Session,
) -> list[Category]:

    """
    查询所有工单分类。
    按照分类 ID 升序排列。
    """

    statement = (
        select(Category)
        .order_by(Category.id.asc())
    )

    return list(
        db.scalars(statement).all()
    )
