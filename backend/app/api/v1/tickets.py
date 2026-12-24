
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    status,
)

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.ticket_export import router as export_router
from app.api.v1.ticket_batch import router as batch_router
from app.api.v1.ticket_staff import router as staff_router
from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.services.audit_log_service import record_audit_event, request_metadata
from app.services.ticket_reassignment import reassign_ticket
from app.services.ticket_deletion import TicketDeletionForbiddenError, delete_ticket
from app.services.ticket_urge import (
    NoRecipient, UrgeCooldown, UrgeUnavailable, ticket_overviews, urge_ticket,
)

from app.models.user import User
from app.models.ticket import Ticket

from app.schemas.ticket import (
    TicketCreate,
    TicketRead,
    TicketListResponse,
    TicketPriority,
    TicketStatus,
    TicketUpdate,
    TicketAssign,
    TicketReassign,
    TicketOverview,
    TicketUrge,
)

from app.services.ticket_service import (
    CategoryNotFoundError,
    TicketNumberLockTimeoutError,
    TicketNumberExhaustedError,
    TicketNumberGenerationError,
    UnsupportedTicketRoleError,
    TicketNotFoundError,
    TicketAssignmentForbiddenError,
    AssigneeNotFoundError,
    AssigneeNotAgentError,
    AssigneeUnavailableError,
    TicketNotAssignableError,
    create_ticket,
    list_tickets as query_tickets,
    get_ticket as query_ticket,
    update_ticket as modify_ticket,
    PriorityChangeRequiredError,
    TicketEditConflictError,
    TicketClosedForEditError,
    assign_ticket as assign_ticket_service,
)

from app.schemas.ticket import TicketStatusUpdate

from app.services.ticket_service import (
    transition_ticket_status as change_ticket_status,
    TicketStatusTransitionForbiddenError,
    TicketStatusTransitionNotAllowedError,
)

from app.schemas.ticket_comment import (
    TicketCommentCreate,
    TicketCommentRead,
    TicketCommentListResponse,
)

from app.services.ticket_service import (
    create_ticket_comment,
    list_ticket_comments as query_ticket_comments,
    TicketClosedForCommentError,
)

from app.schemas.ticket_history import (
    TicketHistoryListResponse,
)
from app.services.ticket_history_service import (
    list_ticket_histories as query_ticket_histories,
)
# ============================================
# FlowDesk Ticket Router
# ============================================

router = APIRouter(
    prefix="/tickets",
    tags=["Tickets"],
)
router.include_router(export_router)
router.include_router(batch_router)
router.include_router(staff_router)


# ============================================
# 1. 创建工单
# ============================================

@router.post(
    "",
    response_model=TicketRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建工单",
)
def create_ticket_endpoint(
    ticket_data: TicketCreate,

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(require_roles("USER")),
    ],
    request: Request,
) -> Ticket:

    """
    创建工单接口。

    1. 验证请求数据。
    2. 获取当前登录用户。
    3. 调用工单 Service。
    4. 处理业务异常。
    5. 返回工单信息。
    """

    try:

        ticket = create_ticket(
            db=db,
            ticket_data=ticket_data,
            current_user=current_user,
        )
        record_audit_event(
            db, actor=current_user, action="ticket.created", resource_type="ticket",
            resource_id=ticket.id, description="创建工单",
            details={"ticket_no": ticket.ticket_no, "priority": ticket.priority},
            request=request,
        )
        return ticket

    except CategoryNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found",
        ) from exc

    except TicketNumberLockTimeoutError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ticket number generation is busy; please retry",
            headers={
                "Retry-After": "1",
            },
        ) from exc

    except TicketNumberExhaustedError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Daily ticket number capacity reached",
        ) from exc

    except TicketNumberGenerationError as exc:

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ticket number generation failed",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc




# ============================================
# 2. 查询工单列表
# ============================================

def _utc_bound(value: AwareDatetime | None) -> datetime | None:
    if value is None:
        return None
    try:
        bound = value.astimezone(timezone.utc).replace(tzinfo=None)
    except OverflowError as exc:
        raise HTTPException(422, "日期超出支持范围。") from exc
    if bound.year < 1000:
        raise HTTPException(422, "日期超出支持范围。")
    return bound


@router.get(
    "",
    response_model=TicketListResponse,
    summary="查询工单列表",
)
def list_tickets_endpoint(

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],

    # 分页参数
    page: Annotated[
        int,
        Query(ge=1),
    ] = 1,

    page_size: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 20,

    # 状态筛选
    status_filter: Annotated[
        TicketStatus | None,
        Query(alias="status"),
    ] = None,

    # 优先级筛选
    priority: Annotated[
        TicketPriority | None,
        Query(),
    ] = None,

    # 分类筛选
    category_id: Annotated[
        int | None,
        Query(gt=0),
    ] = None,

    keyword: Annotated[str | None, Query(max_length=200)] = None,
    created_from: AwareDatetime | None = None,
    created_before: AwareDatetime | None = None,
    urged: bool | None = None,
    assignee_id: Annotated[int | None, Query(gt=0, le=18446744073709551615)] = None,
    unassigned: bool = False,
    sort: Literal["newest", "oldest", "priority"] = "newest",
    archived: Annotated[bool, Query(description="仅管理员：只查询已删除工单")] = False,
) -> TicketListResponse:
    """按创建时间左闭右开筛选。传入带时区的时间，转换为数据库 UTC 时间。"""
    if created_from and created_before and created_from >= created_before:
        raise HTTPException(422, "创建时间范围无效。")
    if unassigned and assignee_id is not None:
        raise HTTPException(422, "不能同时筛选指定负责人和未分配工单。")

    try:

        tickets, total = query_tickets(
            db=db,
            current_user=current_user,
            page=page,
            page_size=page_size,
            status=status_filter,
            priority=priority,
            category_id=category_id,
            keyword=keyword,
            created_from=_utc_bound(created_from),
            created_before=_utc_bound(created_before),
            urged=urged,
            assignee_id=assignee_id,
            unassigned=unassigned,
            sort=sort,
            archived=archived,
        )
        items = ticket_overviews(db, tickets)

    except UnsupportedTicketRoleError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for ticket listing",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc

    # 计算总页数
    total_pages = (
        total + page_size - 1
    ) // page_size

    return TicketListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )



# ============================================
# 3. 查询工单详情
# ============================================

@router.get(
    "/{ticket_id}",
    response_model=TicketOverview,
    summary="查询工单详情",
)
def get_ticket_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    archived: Annotated[bool, Query(description="仅管理员：只读归档详情")] = False,

) -> TicketOverview:

    """
    查询指定工单详情。

    1. 验证工单 ID。
    2. 获取当前登录用户。
    3. 调用 Service 查询工单。
    4. 处理权限和业务异常。
    5. 返回工单详情。
    """

    try:

        ticket = query_ticket(
            db=db,
            current_user=current_user,
            ticket_id=ticket_id,
            archived=archived,
            include_workflow_revision=True,
        )

        return ticket_overviews(db, [ticket])[0]

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except UnsupportedTicketRoleError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for ticket access",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc



# ============================================
# 4. 修改工单
# ============================================

@router.patch(
    "/{ticket_id}",
    response_model=TicketRead,
    summary="修改工单",
)
def update_ticket_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    ticket_data: TicketUpdate,

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    request: Request,

) -> Ticket:

    """
    修改工单接口。

    1. 验证工单 ID。
    2. 获取当前登录用户。
    3. 调用修改工单 Service。
    4. 处理业务异常。
    5. 返回修改后的工单。
    """

    try:

        ip, agent = request_metadata(request)
        return modify_ticket(
            db=db,
            ticket_data=ticket_data,
            current_user=current_user,
            ticket_id=ticket_id,
            ip_address=ip,
            user_agent=agent,
        )

    except TicketClosedForEditError as exc:
        raise HTTPException(409, "工单已关闭，无法修改。") from exc

    except PriorityChangeRequiredError as exc:
        raise HTTPException(403, "请由管理员通过调整优先级操作提交。") from exc

    except TicketEditConflictError as exc:
        raise HTTPException(409, "工单内容已变化，请核对最新信息后重新编辑。") from exc

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except CategoryNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found",
        ) from exc

    except UnsupportedTicketRoleError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for ticket update",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc



# ============================================
# 5. 分配工单负责人
# ============================================

@router.patch(
    "/{ticket_id}/assign",
    response_model=TicketRead,
    summary="分配工单负责人",
)
def assign_ticket_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    assignment_data: TicketAssign,

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    request: Request,

) -> Ticket:

    """
    分配工单负责人。

    1. 验证工单 ID。
    2. 获取当前登录用户。
    3. 调用分配工单 Service。
    4. 处理业务异常。
    5. 返回分配后的工单。
    """

    try:

        ip, agent = request_metadata(request)
        return assign_ticket_service(
            db=db, ticket_id=ticket_id, assignee_id=assignment_data.assignee_id,
            current_user=current_user, ip_address=ip, user_agent=agent,
        )

    except TicketAssignmentForbiddenError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only ADMIN can assign tickets",
        ) from exc

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except AssigneeNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignee not found",
        ) from exc

    except AssigneeNotAgentError as exc:

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Assignee must be an active AGENT",
        ) from exc

    except TicketNotAssignableError as exc:

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket is not available for assignment",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc



# ============================================
# 6. 工单状态流转
# ============================================

@router.patch(
    "/{ticket_id}/status",
    response_model=TicketRead,
    summary="修改工单状态",
)
def transition_ticket_status_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    status_data: TicketStatusUpdate,

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    request: Request,

) -> Ticket:

    """
    工单状态流转接口。

    1. 验证工单 ID。
    2. 获取当前登录用户。
    3. 调用状态流转 Service。
    4. 处理业务异常。
    5. 返回修改后的工单。
    """

    try:

        ip, agent = request_metadata(request)
        expected = (
            (status_data.expected_status, status_data.expected_assignee_id)
            if status_data.expected_status is not None else None
        )
        return change_ticket_status(
            db=db, ticket_id=ticket_id, target_status=status_data.status,
            current_user=current_user, expected=expected,
            expected_workflow_revision=status_data.expected_workflow_revision,
            ip_address=ip, user_agent=agent,
        )

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except TicketStatusTransitionForbiddenError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to perform this transition",
        ) from exc

    except AssigneeUnavailableError as exc:
        raise HTTPException(status_code=409, detail="原负责人已停用或不再是处理人员，请联系管理员恢复账号后再操作。") from exc

    except TicketStatusTransitionNotAllowedError as exc:

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invalid ticket status transition",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc



# ============================================
# 7. 创建工单评论
# ============================================

@router.post(
    "/{ticket_id}/comments",
    response_model=TicketCommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建工单评论",
)
def create_ticket_comment_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    comment_data: TicketCommentCreate,

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    request: Request,

) -> TicketCommentRead:

    try:

        comment = create_ticket_comment(
            db=db,
            ticket_id=ticket_id,
            comment_data=comment_data,
            current_user=current_user,
        )
        record_audit_event(
            db, actor=current_user, action="ticket.comment_added", resource_type="ticket",
            resource_id=ticket_id, description="新增工单评论",
            details={"comment_id": getattr(comment, "id", None)}, request=request,
        )
        return comment

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except UnsupportedTicketRoleError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for commenting",
        ) from exc

    except TicketClosedForCommentError as exc:

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Closed ticket does not accept new comments",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc


# ============================================
# 8. 查询工单评论
# ============================================

@router.get(
    "/{ticket_id}/comments",
    response_model=TicketCommentListResponse,
    summary="查询工单评论",
)
def list_ticket_comments_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],

    page: Annotated[
        int,
        Query(ge=1),
    ] = 1,

    page_size: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 20,
    archived: Annotated[bool, Query(description="仅管理员：归档评论只读")] = False,

) -> TicketCommentListResponse:

    try:

        comments, total = query_ticket_comments(
            db=db,
            current_user=current_user,
            ticket_id=ticket_id,
            page=page,
            page_size=page_size,
            archived=archived,
        )

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except UnsupportedTicketRoleError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for comment listing",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc

    total_pages = (
        total + page_size - 1
    ) // page_size

    return TicketCommentListResponse(
        items=comments,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )




# ============================================
# 9. 查询工单操作历史
# ============================================

@router.get(
    "/{ticket_id}/histories",
    response_model=TicketHistoryListResponse,
    summary="查询工单操作历史",
)
def list_ticket_histories_endpoint(

    ticket_id: Annotated[
        int,
        Path(gt=0),
    ],

    db: Annotated[
        Session,
        Depends(get_db),
    ],

    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],

    # 分页参数
    page: Annotated[
        int,
        Query(ge=1),
    ] = 1,

    page_size: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 20,

    newest_first: Annotated[bool, Query(description="按最新操作优先返回")] = False,
    archived: Annotated[bool, Query(description="仅管理员：归档历史只读")] = False,

) -> TicketHistoryListResponse:

    """
    查询工单操作历史。

    1. 验证工单 ID。
    2. 获取当前登录用户。
    3. 验证工单访问权限。
    4. 调用 History Service。
    5. 执行分页。
    6. 返回历史记录。
    """

    try:

        histories, total = query_ticket_histories(
            db=db,
            current_user=current_user,
            ticket_id=ticket_id,
            page=page,
            page_size=page_size,
            newest_first=newest_first,
            archived=archived,
        )

    except TicketNotFoundError as exc:

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        ) from exc

    except UnsupportedTicketRoleError as exc:

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unsupported role for ticket history access",
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc

    # ----------------------------------------
    # 计算总页数
    # ----------------------------------------

    total_pages = (
        total + page_size - 1
    ) // page_size

    # ----------------------------------------
    # 返回分页响应
    # ----------------------------------------

    return TicketHistoryListResponse(
        items=histories,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.delete(
    "/{ticket_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="管理员逻辑删除工单",
)
def delete_ticket_endpoint(
    ticket_id: Annotated[int, Path(gt=0, le=18446744073709551615)],
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> None:
    ip, agent = request_metadata(request)
    try:
        delete_ticket(db, ticket_id, actor, ip_address=ip, user_agent=agent)
    except TicketDeletionForbiddenError as exc:
        raise HTTPException(403, "仅管理员可删除工单。") from exc
    except TicketNotFoundError as exc:
        raise HTTPException(404, "工单不存在。") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, "暂时无法确认删除结果，请稍后重试。") from exc


@router.patch("/{ticket_id}/reassign", response_model=TicketRead, summary="管理员转派工单")
def reassign_ticket_endpoint(
    ticket_id: Annotated[int, Path(gt=0, le=18446744073709551615)],
    data: TicketReassign,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> Ticket:
    ip, agent = request_metadata(request)
    try:
        return reassign_ticket(db, ticket_id, data, actor, ip_address=ip, user_agent=agent)
    except TicketAssignmentForbiddenError as exc:
        raise HTTPException(403, "仅管理员可转派工单。") from exc
    except TicketNotFoundError as exc:
        raise HTTPException(404, "工单不存在或已删除。") from exc
    except TicketNotAssignableError as exc:
        raise HTTPException(409, "负责人或状态已变化，请重新核对工单。") from exc
    except AssigneeNotAgentError as exc:
        raise HTTPException(422, "请选择其他已启用的处理人员。") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, "暂时无法确认转派结果，请刷新后核对负责人。") from exc


@router.post("/{ticket_id}/urge", response_model=TicketOverview, summary="创建人催办工单")
def urge_ticket_endpoint(
    ticket_id: Annotated[int, Path(gt=0, le=18446744073709551615)],
    data: TicketUrge,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[User, Depends(require_roles("USER"))],
    request: Request,
) -> TicketOverview:
    ip, agent = request_metadata(request)
    try:
        return urge_ticket(db, ticket_id, data, actor, ip_address=ip, user_agent=agent)
    except TicketNotFoundError as exc:
        raise HTTPException(404, "工单不存在或无权查看。") from exc
    except UrgeUnavailable as exc:
        raise HTTPException(409, "工单当前状态不支持催办，请刷新后查看。") from exc
    except UrgeCooldown as exc:
        raise HTTPException(429, "已收到催办，请稍后再试。",
                            headers={"Retry-After": str(exc.seconds)}) from exc
    except NoRecipient as exc:
        raise HTTPException(503, "暂无可接收通知的账号，本次催办未发送。") from exc
    except SQLAlchemyError as exc:
        raise HTTPException(503, "无法确认结果，请刷新工单核对催办记录。") from exc
