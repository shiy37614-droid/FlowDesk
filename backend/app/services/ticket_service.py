
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import case, func, or_, select, text
from typing import Literal
from sqlalchemy.exc import SQLAlchemyError, TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session, selectinload

from app.db.session import engine, ticket_number_lock_engine
from app.models.category import Category
from app.models.audit_log import AuditLog
from app.models.ticket import Ticket
from app.models.ticket_comment import TicketComment
from app.models.ticket_history import TicketHistory
from app.models.user import User
from app.services.email_outbox_service import queue_ticket_event_email

from app.schemas.ticket import (
    TicketCreate,
    TicketPriority,
    TicketStatus,
    TicketUpdate,
)

from app.schemas.ticket_comment import TicketCommentCreate

# ============================================
# 1. 自定义业务异常
# ============================================

class CategoryNotFoundError(Exception):
    """工单分类不存在。"""


class TicketNumberLockTimeoutError(Exception):
    """获取工单编号锁超时。"""


class TicketNumberExhaustedError(Exception):
    """当日工单编号已经用完。"""


class TicketNumberGenerationError(Exception):
    """工单编号生成失败。"""

class UnsupportedTicketRoleError(Exception):
    """当前用户角色不支持工单列表访问。"""

class TicketNotFoundError(Exception):
    """工单不存在或当前用户无权查看。"""


class TicketAssignmentForbiddenError(Exception):
    """当前用户没有分配工单的权限。"""


class AssigneeNotFoundError(Exception):
    """指定的负责人不存在。"""


class AssigneeNotAgentError(Exception):
    """指定的负责人不是 AGENT 角色或已停用。"""


class AssigneeUnavailableError(Exception):
    """重新打开时原负责人已停用或不再是 AGENT。"""


class TicketNotAssignableError(Exception):
    """工单当前状态不允许分配。"""


class TicketStatusTransitionForbiddenError(Exception):
    """当前用户没有权限执行该状态流转。"""


class TicketStatusTransitionNotAllowedError(Exception):
    """当前工单状态不允许转换到目标状态。"""

class TicketClosedForEditError(Exception):
    """已关闭工单不允许修改基本信息。"""


class TicketClosedForCommentError(Exception):
    """已关闭工单不允许新增评论。"""


# ============================================
# 工单状态流转规则
# ============================================

VALID_STATUS_TRANSITIONS = {
    ("ASSIGNED", "IN_PROGRESS"),
    ("IN_PROGRESS", "RESOLVED"),
    ("RESOLVED", "CLOSED"),
    ("RESOLVED", "IN_PROGRESS"),
}

AGENT_STATUS_TRANSITIONS = {
    ("ASSIGNED", "IN_PROGRESS"),
    ("IN_PROGRESS", "RESOLVED"),
}

USER_STATUS_TRANSITIONS = {
    ("RESOLVED", "CLOSED"),
    ("RESOLVED", "IN_PROGRESS"),
}




# ============================================
# 2. MySQL 命名锁
# ============================================

@contextmanager
def _ticket_number_lock(
    db: Session,
    lock_name: str,
) -> Iterator[None]:
    """
    使用独立数据库连接持有 MySQL 命名锁。

    锁必须一直持有到工单事务提交完成。
    """

    # 正式 Session 使用同库专用锁池；独立测试/外部绑定仍使用其自身的连接。
    bind = db.get_bind()
    lock_bind = ticket_number_lock_engine if bind is engine else bind
    try:
        lock_connection = lock_bind.connect()
    except PoolTimeoutError as exc:
        raise TicketNumberLockTimeoutError("Ticket number lock pool is busy") from exc

    acquired = False

    try:

        try:
            result = lock_connection.execute(
                text("SELECT GET_LOCK(:lock_name, :timeout)"),
                {"lock_name": lock_name, "timeout": 10},
            ).scalar_one()
        except SQLAlchemyError:
            # 连接异常时无法确定服务器是否已经授予命名锁；禁止回池。
            lock_connection.invalidate()
            raise

        if result != 1:
            if result != 0:
                lock_connection.invalidate()
            raise TicketNumberLockTimeoutError("Could not acquire ticket number lock")

        acquired = True

        try:
            yield
        except BaseException:
            # 失败时先结束业务事务，再释放命名锁；绝不让下一位持锁者
            # 在上一笔仍未回滚时开始取号。
            try:
                db.rollback()
            except Exception:
                db.invalidate()
                raise
            raise

    finally:

        if acquired:

            try:

                released = lock_connection.execute(
                    text("SELECT RELEASE_LOCK(:lock_name)"),
                    {
                        "lock_name": lock_name,
                    },
                ).scalar_one()

                if released != 1:
                    lock_connection.invalidate()

            except SQLAlchemyError:

                # 避免将仍持有命名锁的连接放回连接池
                lock_connection.invalidate()

        try:
            lock_connection.close()

        except SQLAlchemyError:
            lock_connection.invalidate()


# ============================================
# 3. 生成下一个工单编号
# ============================================

def _next_ticket_number(
    db: Session,
    prefix: str,
) -> str:
    """
    查询当日最后一个工单编号，并生成下一个编号。

    示例：
        FD-20261123-00001
        FD-20261123-00002
    """

    latest_ticket_no = db.scalar(
        select(Ticket.ticket_no)
        .where(
            Ticket.ticket_no.like(
                f"{prefix}%"
            )
        )
        .order_by(
            Ticket.ticket_no.desc()
        )
        .limit(1)
        # 鉴权可能在等待命名锁之前就建立了可重复读快照。
        # 锁定读获取上一位持锁者刚提交的编号，避免从旧快照重复分配。
        .with_for_update()
    )

    # 当日第一张工单
    if latest_ticket_no is None:

        next_sequence = 1

    else:

        suffix = latest_ticket_no[len(prefix):]

        if (not latest_ticket_no.startswith(prefix) or len(suffix) != 5
                or not suffix.isascii() or not suffix.isdigit() or suffix == "00000"):

            raise TicketNumberGenerationError(
                "Invalid existing ticket number"
            )

        current_sequence = int(suffix)

        if current_sequence >= 99999:

            raise TicketNumberExhaustedError(
                "Daily ticket number limit reached"
            )

        next_sequence = current_sequence + 1

    return f"{prefix}{next_sequence:05d}"


# ============================================
# 4. 创建工单
# ============================================

def create_ticket(
    db: Session,
    ticket_data: TicketCreate,
    current_user: User,
) -> Ticket:
    """
    创建工单。

    1. 生成当日编号前缀。
    2. 获取 MySQL 命名锁。
    3. 检查分类是否存在。
    4. 生成唯一工单编号。
    5. 创建 Ticket ORM 对象。
    6. 创建 TicketHistory 历史记录。
    7. 在同一个事务中提交。
    8. 返回工单对象。
    """

    # ----------------------------------------
    # 生成 UTC 日期
    # ----------------------------------------

    now = datetime.now(timezone.utc)

    date_part = now.strftime("%Y%m%d")

    prefix = f"FD-{date_part}-"

    # ----------------------------------------
    # 生成数据库级命名锁名称
    # ----------------------------------------

    database_name = db.get_bind().url.database or ""

    database_key = sha256(
        database_name.encode("utf-8")
    ).hexdigest()[:12]

    lock_name = (
        f"flowdesk:{database_key}:ticket:{date_part}"
    )

    try:

        # ====================================
        # 持有编号锁，直到事务提交结束
        # ====================================

        with _ticket_number_lock(db, lock_name):

            # --------------------------------
            # 检查工单分类
            # --------------------------------

            category = db.get(
                Category,
                ticket_data.category_id,
            )

            if category is None:

                raise CategoryNotFoundError(
                    "Category does not exist"
                )

            # --------------------------------
            # 生成工单编号
            # --------------------------------

            ticket_no = _next_ticket_number(
                db,
                prefix,
            )

            # --------------------------------
            # 创建工单 ORM 对象
            # --------------------------------

            new_ticket = Ticket(
                ticket_no=ticket_no,
                title=ticket_data.title,
                description=ticket_data.description,
                priority=ticket_data.priority,

                status="OPEN",

                creator_id=current_user.id,
                assignee_id=None,

                category_id=ticket_data.category_id,

                deleted_at=None,
            )

            db.add(new_ticket)

            # 先写入工单，获取自增主键
            db.flush()

            # --------------------------------
            # 创建工单历史记录
            # --------------------------------

            history = TicketHistory(
                ticket_id=new_ticket.id,
                operator_id=current_user.id,

                action_type="CREATE",
                field_name="ticket",

                old_value=None,

                new_value={
                    "ticket_no": new_ticket.ticket_no,
                    "title": new_ticket.title,
                    "priority": new_ticket.priority,
                    "status": new_ticket.status,
                    "category_id": new_ticket.category_id,
                },
            )

            db.add(history)

            db.flush()

            # 新工单创建后通知管理员（邮件地址由管理员自行维护）。
            admin_users = db.scalars(
                select(User).where(User.role.has(code="ADMIN"))
            ).all()
            for admin_user in admin_users:
                if admin_user.id == current_user.id:
                    continue
                queue_ticket_event_email(
                    db,
                    recipient=admin_user,
                    ticket_id=new_ticket.id,
                    ticket_no=new_ticket.ticket_no,
                    event_key=f"ticket:{new_ticket.id}:created",
                    subject="新工单待处理",
                    message=f"系统创建了一张新工单：{new_ticket.title}。请登录 FlowDesk 查看最新分派情况。",
                )

            # 新工单创建事件：执行管理员配置的自动化规则（同一事务）。
            from app.services.automation_service import apply_creation_rules
            if apply_creation_rules(db, new_ticket):
                db.flush()

            # --------------------------------
            # 刷新工单对象
            # --------------------------------

            db.refresh(new_ticket)

            # --------------------------------
            # 提交事务
            # --------------------------------

            db.commit()

            return new_ticket

    except Exception:

        # 任意步骤失败，回滚当前事务
        db.rollback()

        raise


# ============================================
# 5. 查询工单列表
# ============================================

def ticket_query_parts(
    current_user: User,
    *,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category_id: int | None = None,
    keyword: str | None = None,
    created_from: datetime | None = None,
    created_before: datetime | None = None,
    urged: bool | None = None,
    assignee_id: int | None = None,
    unassigned: bool = False,
    sort: Literal["newest", "oldest", "priority"] = "newest",
    archived: bool = False,
) -> tuple[list, list]:
    """列表及导出共用的角色范围、条件和稳定排序。"""
    # ----------------------------------------
    # 2. 获取当前用户角色
    # ----------------------------------------

    role = current_user.role

    role_code = (
        role.code.strip().upper()
        if role is not None and isinstance(role.code, str)
        else None
    )

    # ----------------------------------------
    # 3. 基础查询条件
    # ----------------------------------------

    if archived and role_code != "ADMIN":
        raise UnsupportedTicketRoleError("Only admins can read archived tickets")

    conditions = [
        Ticket.deleted_at.is_not(None) if archived else Ticket.deleted_at.is_(None)
    ]

    # ----------------------------------------
    # 4. 根据角色限制工单可见范围
    # ----------------------------------------

    if role_code == "ADMIN":

        # 管理员查看当前查询范围内的所有工单
        pass

    elif role_code == "AGENT":

        # 处理人员只能查看分配给自己的工单
        conditions.append(
            Ticket.assignee_id == current_user.id
        )

    elif role_code == "USER":

        # 普通用户只能查看自己创建的工单
        conditions.append(
            Ticket.creator_id == current_user.id
        )

    else:

        raise UnsupportedTicketRoleError(
            "Unsupported role for ticket listing"
        )

    # ----------------------------------------
    # 5. 状态筛选
    # ----------------------------------------

    if status is not None:

        conditions.append(
            Ticket.status == status
        )

    # ----------------------------------------
    # 6. 优先级筛选
    # ----------------------------------------

    if priority is not None:

        conditions.append(
            Ticket.priority == priority
        )

    # ----------------------------------------
    # 7. 分类筛选
    # ----------------------------------------

    if category_id is not None:

        conditions.append(
            Ticket.category_id == category_id
        )
    # 催办次数与列表徽标都基于 URGE 历史。EXISTS 不会因多次催办重复计数。
    if keyword and (term := keyword.strip()):
        conditions.append(or_(Ticket.title.icontains(term, autoescape=True),
                              Ticket.ticket_no.icontains(term, autoescape=True)))
    if created_from is not None:
        conditions.append(Ticket.created_at >= created_from)
    if created_before is not None:
        conditions.append(Ticket.created_at < created_before)
    if urged is not None:
        has_urge = select(TicketHistory.id).where(
            TicketHistory.ticket_id == Ticket.id, TicketHistory.action_type == "URGE"
        ).exists()
        conditions.append(has_urge if urged else ~has_urge)
    if assignee_id is not None:
        conditions.append(Ticket.assignee_id == assignee_id)
    if unassigned:
        conditions.append(Ticket.assignee_id.is_(None))

    order = [Ticket.created_at.desc(), Ticket.id.desc()]
    if sort == "oldest":
        order = [Ticket.created_at.asc(), Ticket.id.asc()]
    elif sort == "priority":
        order.insert(0, case({"HIGH": 2, "NORMAL": 1}, value=Ticket.priority, else_=0).desc())

    return conditions, order


def list_tickets(
    db: Session,
    current_user: User,
    *,
    page: int = 1,
    page_size: int = 20,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category_id: int | None = None,
    keyword: str | None = None,
    created_from: datetime | None = None,
    created_before: datetime | None = None,
    urged: bool | None = None,
    assignee_id: int | None = None,
    unassigned: bool = False,
    sort: Literal["newest", "oldest", "priority"] = "newest",
    archived: bool = False,
) -> tuple[list[Ticket], int]:
    """按共享权限范围、筛选、排序分页。"""
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("Invalid pagination parameters")
    conditions, order = ticket_query_parts(
        current_user, status=status, priority=priority, category_id=category_id,
        keyword=keyword, created_from=created_from, created_before=created_before,
        urged=urged, assignee_id=assignee_id, unassigned=unassigned, sort=sort, archived=archived,
    )

    # ----------------------------------------
    # 9. 统计符合条件的工单数量
    # ----------------------------------------

    total = db.scalar(
        select(
            func.count(Ticket.id)
        ).where(
            *conditions
        )
    ) or 0

    # ----------------------------------------
    # 10. 分页查询
    # ----------------------------------------

    statement = (
        select(Ticket)
        .where(*conditions)
        .order_by(*order)
        .offset(
            (page - 1) * page_size
        )
        .limit(page_size)
    )

    tickets = db.scalars(
        statement
    ).all()

    # ----------------------------------------
    # 11. 返回结果
    # ----------------------------------------

    return list(tickets), int(total)

# ============================================
# 6. 查询工单详情
# ============================================

def get_ticket(
    db: Session,
    current_user: User,
    ticket_id: int,
    *,
    archived: bool = False,
    include_workflow_revision: bool = False,
) -> Ticket:
    """
    查询工单详情。

    1. 获取当前用户角色。
    2. 根据角色确定工单访问范围。
    3. 默认排除已删除工单；管理员显式选择归档时只查询已删除工单。
    4. 查询指定工单。
    5. 无权访问或工单不存在时返回统一异常。
    """

    # ----------------------------------------
    # 1. 获取当前用户角色
    # ----------------------------------------

    role = current_user.role

    role_code = (
        role.code.strip().upper()
        if role is not None and isinstance(role.code, str)
        else None
    )

    # ----------------------------------------
    # 2. 基础查询条件
    # ----------------------------------------

    if archived and role_code != "ADMIN":
        raise UnsupportedTicketRoleError("Only admins can read archived tickets")

    conditions = [
        Ticket.id == ticket_id,
        Ticket.deleted_at.is_not(None) if archived else Ticket.deleted_at.is_(None),
    ]

    # ----------------------------------------
    # 3. 根据角色限制访问范围
    # ----------------------------------------

    if role_code == "ADMIN":

        # 管理员可以查看当前查询范围内的所有工单
        pass

    elif role_code == "AGENT":

        # 处理人员只能查看分配给自己的工单
        conditions.append(
            Ticket.assignee_id == current_user.id
        )

    elif role_code == "USER":

        # 普通用户只能查看自己创建的工单
        conditions.append(
            Ticket.creator_id == current_user.id
        )

    else:

        raise UnsupportedTicketRoleError(
            "Unsupported role for ticket access"
        )

    # ----------------------------------------
    # 4. 查询工单
    # ----------------------------------------

    if include_workflow_revision:
        # 同一 SELECT 返回状态、负责人、版本。普通列表不执行此聚合。
        revision = (
            select(func.max(TicketHistory.id))
            .where(TicketHistory.ticket_id == Ticket.id,
                   TicketHistory.field_name.in_(("status", "assignee_id")))
            .correlate(Ticket).scalar_subquery()
        )
        row = db.execute(select(Ticket, revision).where(*conditions)).one_or_none()
        ticket = row[0] if row is not None else None
        if row is not None:
            ticket.workflow_revision = str(row[1] or 0)
    else:
        ticket = db.scalar(select(Ticket).where(*conditions))

    # ----------------------------------------
    # 5. 不存在或无权访问
    # ----------------------------------------

    if ticket is None:

        raise TicketNotFoundError(
            "Ticket not found"
        )

    return ticket


# ============================================
# 7. 修改工单
# ============================================

class PriorityChangeRequiredError(Exception):
    """员工实际调级需要通过专用入口提交原因。"""


class TicketEditConflictError(Exception):
    """提交时工单字段已变化，必须重新核对。"""


def update_ticket(
    db: Session,
    ticket_data: TicketUpdate,
    current_user: User,
    ticket_id: int,
    *,
    via_guidance: bool = False,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Ticket:
    """
    修改工单。

    1. 根据角色确定修改权限。
    2. 使用 SELECT FOR UPDATE 锁定工单。
    3. 查询并验证工单分类。
    4. 只修改客户端实际提交的字段。
    5. 为每个发生变化的字段创建历史记录。
    6. 在同一个事务中提交工单和历史记录。
    """

    try:

        # ------------------------------------
        # 1. 获取当前用户角色
        # ------------------------------------

        role = current_user.role

        role_code = (
            role.code.strip().upper()
            if role is not None
            and isinstance(role.code, str)
            else None
        )

        # ------------------------------------
        # 2. 构建权限条件
        # ------------------------------------

        conditions = [
            Ticket.id == ticket_id,
            Ticket.deleted_at.is_(None),
        ]
        changes = ticket_data.model_dump(exclude_unset=True, exclude={"expected"})

        # 仅已验证签名的 AI 建议采纳服务可显式进入此分支，HTTP 普通 PATCH 不接受该开关。
        if via_guidance:
            if role_code not in ("ADMIN", "AGENT") or set(changes) - {"category_id", "priority"} or ticket_data.expected is not None:
                raise UnsupportedTicketRoleError("Unsupported guidance update")

        if role_code == "ADMIN":

            pass

        elif role_code == "AGENT" and via_guidance:

            conditions.append(Ticket.assignee_id == current_user.id)

        elif role_code == "USER" and not via_guidance:

            conditions.extend([
                Ticket.creator_id == current_user.id,
                Ticket.status == "OPEN",
                Ticket.assignee_id.is_(None),
            ])

        else:

            raise UnsupportedTicketRoleError(
                "Unsupported role for ticket update"
            )

        # ------------------------------------
        # 3. 查询并锁定工单
        # ------------------------------------

        ticket = db.scalar(
            select(Ticket)
            .where(*conditions)
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        if ticket is None:

            raise TicketNotFoundError(
                "Ticket not found"
            )

        # 使用锁内读到的状态，避免编辑页面打开后工单已被另一请求关闭。
        if ticket.status == "CLOSED":
            raise TicketClosedForEditError()

        # ------------------------------------
        # 4. 获取客户端实际提交的字段
        # ------------------------------------

        if via_guidance and ticket.status not in ("OPEN", "ASSIGNED", "IN_PROGRESS"):
            raise TicketEditConflictError()

        # 普通编辑不能绕过管理员专用调级入口；原样回传优先级允许兼容。
        if (not via_guidance and role_code != "USER" and "priority" in changes
                and changes["priority"] != ticket.priority):
            raise PriorityChangeRequiredError()

        # 比较锁内最新值。只校验修改字段；其他字段的并发变化不会误阻塞编辑。
        # 如果当前值已经等于目标值（如上次提交成功但响应丢失），允许幂等重试。
        if ticket_data.expected is not None:
            for name, value in changes.items():
                if getattr(ticket, name) not in (getattr(ticket_data.expected, name), value):
                    raise TicketEditConflictError()

        # 5. 验证分类是否存在
        # ------------------------------------

        if "category_id" in changes:

            category = db.get(
                Category,
                changes["category_id"],
            )

            if category is None:

                raise CategoryNotFoundError(
                    "Category does not exist"
                )

        # ------------------------------------
        # 6. 修改字段并创建历史记录
        # ------------------------------------

        changed_fields = []
        for field_name, new_value in changes.items():

            old_value = getattr(
                ticket,
                field_name,
            )

            # 值没有发生变化，不记录历史
            if old_value == new_value:
                continue

            changed_fields.append(field_name)
            # 修改工单字段
            setattr(
                ticket,
                field_name,
                new_value,
            )

            # 创建对应的历史记录
            history = TicketHistory(
                ticket_id=ticket.id,
                operator_id=current_user.id,

                action_type="UPDATE",
                field_name=field_name,

                old_value=old_value,
                new_value=new_value,
            )

            db.add(history)

        # ------------------------------------
        # 7. 提交事务（AI 采纳已有独立系统审计，不重复记录）
        # ------------------------------------

        if changed_fields and not via_guidance:
            db.add(AuditLog(
                actor_user_id=current_user.id,
                actor_username=current_user.username,
                actor_role=role_code,
                action="ticket.updated",
                resource_type="ticket",
                resource_id=str(ticket.id),
                description="修改工单信息",
                details={"changed_fields": sorted(changed_fields)},
                ip_address=ip_address,
                user_agent=user_agent,
            ))
        db.flush()

        db.commit()

        # ------------------------------------
        # 8. 刷新 ORM 对象
        # ------------------------------------

        db.refresh(ticket)

        return ticket

    except Exception:

        db.rollback()

        raise



# ============================================
# 8. 分配工单负责人
# ============================================

def apply_assignment(db: Session, ticket: Ticket, assignee: User, current_user: User) -> None:
    """调用方已锁定并校验工单与负责人，负责统一提交。"""
    # ------------------------------------
    # 6. 保存修改前的数据
    # ------------------------------------

    old_assignee_id = ticket.assignee_id
    old_status = ticket.status

    # ------------------------------------
    # 7. 修改工单
    # ------------------------------------

    ticket.assignee_id = assignee.id
    ticket.status = "ASSIGNED"

    # ------------------------------------
    # 8. 创建负责人变更历史
    # ------------------------------------

    assignee_history = TicketHistory(
        ticket_id=ticket.id,
        operator_id=current_user.id,

        action_type="ASSIGN",
        field_name="assignee_id",

        old_value=old_assignee_id,
        new_value=assignee.id,
    )

    db.add(assignee_history)

    # ------------------------------------
    # 9. 创建状态变更历史
    # ------------------------------------

    status_history = TicketHistory(
        ticket_id=ticket.id,
        operator_id=current_user.id,

        action_type="ASSIGN",
        field_name="status",

        old_value=old_status,
        new_value="ASSIGNED",
    )

    db.add(status_history)

    # 给新负责人和工单创建人发送分配通知。
    db.flush()
    ticket.workflow_revision = str(status_history.id)
    queue_ticket_event_email(
        db,
        recipient=assignee,
        ticket_id=ticket.id,
        ticket_no=ticket.ticket_no,
        event_key=f"ticket:{ticket.id}:assigned:{assignee.id}",
        subject="你收到一张新分配工单",
        message=f"管理员已将工单 {ticket.ticket_no}（{ticket.title}）分配给你。",
    )
    if ticket.creator_id != assignee.id:
        queue_ticket_event_email(
            db,
            recipient=ticket.creator,
            ticket_id=ticket.id,
            ticket_no=ticket.ticket_no,
            event_key=f"ticket:{ticket.id}:assigned:{assignee.id}",
            subject="工单已分配负责人",
            message=f"你的工单 {ticket.ticket_no}（{ticket.title}）已分配给处理人员。",
        )


def assign_ticket(
    db: Session,
    ticket_id: int,
    assignee_id: int,
    current_user: User,
    *,
    via_ai: bool = False,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Ticket:
    """
    分配工单负责人。

    1. 验证当前用户是否为 ADMIN。
    2. 使用 SELECT FOR UPDATE 锁定工单。
    3. 验证工单是否可以分配。
    4. 查询指定负责人。
    5. 验证负责人是否为 AGENT。
    6. 修改 assignee_id 和 status。
    7. 创建两条操作历史记录。
    8. 在同一个事务中提交。
    """

    try:

        # ------------------------------------
        # 1. 验证当前用户角色
        # ------------------------------------

        role = current_user.role

        role_code = (
            role.code.strip().upper()
            if role is not None
            and isinstance(role.code, str)
            else None
        )

        if role_code != "ADMIN":

            raise TicketAssignmentForbiddenError(
                "Only ADMIN can assign tickets"
            )

        # ------------------------------------
        # 2. 锁定工单
        # ------------------------------------

        ticket = db.scalar(
            select(Ticket)
            .where(
                Ticket.id == ticket_id,
                Ticket.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        if ticket is None:

            raise TicketNotFoundError(
                "Ticket not found"
            )

        # ------------------------------------
        # 3. 检查工单状态
        # ------------------------------------

        if (
            ticket.status != "OPEN"
            or ticket.assignee_id is not None
        ):

            raise TicketNotAssignableError(
                "Ticket is not available for assignment"
            )

        # ------------------------------------
        # 4. 查询负责人
        # ------------------------------------

        # 锁定读而非 db.get：鉴权可能早已建立旧快照。
        # 与停用、降级账号的写锁互斥，提交前不允许负责人变成不可用。
        assignee = db.scalar(
            select(User).where(User.id == assignee_id)
            .with_for_update(read=True).execution_options(populate_existing=True)
        )

        if assignee is None:

            raise AssigneeNotFoundError(
                "Assignee does not exist"
            )

        # ------------------------------------
        # 5. 验证负责人角色
        # ------------------------------------

        assignee_role = assignee.role

        assignee_role_code = (
            assignee_role.code.strip().upper()
            if assignee_role is not None
            and isinstance(assignee_role.code, str)
            else None
        )

        if assignee_role_code != "AGENT" or not assignee.is_active:

            raise AssigneeNotAgentError(
                "Assignee must be an active AGENT"
            )

        apply_assignment(db, ticket, assignee, current_user)
        if not via_ai:
            db.add(AuditLog(
                actor_user_id=current_user.id, actor_username=current_user.username, actor_role=role_code,
                action="ticket.assigned", resource_type="ticket", resource_id=str(ticket.id),
                description="分配工单负责人", details={"assignee_id": assignee.id},
                ip_address=ip_address, user_agent=user_agent,
            ))

        # ------------------------------------
        # 10. 提交事务
        # ------------------------------------

        db.flush()
        db.refresh(ticket)
        db.commit()
        return ticket

    except Exception:

        db.rollback()

        raise



# ============================================
# 9. 工单状态流转
# ============================================

def current_workflow_revision(db: Session, ticket_id: int) -> str:
    """调用方已锁定工单，锁定读取最新状态或负责人历史（不是旧事务快照）。"""
    latest = db.scalar(
        select(TicketHistory.id).where(
            TicketHistory.ticket_id == ticket_id,
            TicketHistory.field_name.in_(("status", "assignee_id")),
        ).order_by(TicketHistory.id.desc()).limit(1).with_for_update(read=True)
    )
    return str(latest or 0)


def transition_ticket_status(
    db: Session,
    ticket_id: int,
    target_status: TicketStatus,
    current_user: User,
    *,
    expected: tuple[TicketStatus, int | None] | None = None,
    expected_workflow_revision: str | None = None,
    via_ai: bool = False,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Ticket:
    """
    修改工单状态。

    1. 获取当前用户角色。
    2. 使用 SELECT FOR UPDATE 锁定工单。
    3. 验证工单访问权限。
    4. 验证状态流转是否合法。
    5. 验证角色是否允许执行该流转。
    6. 修改工单状态。
    7. 创建操作历史记录。
    8. 在同一个事务中提交。
    """

    try:

        # ------------------------------------
        # 1. 获取当前用户角色
        # ------------------------------------

        role = current_user.role

        role_code = (
            role.code.strip().upper()
            if role is not None
            and isinstance(role.code, str)
            else None
        )

        # ------------------------------------
        # 2. 锁定工单
        # ------------------------------------

        ticket = db.scalar(
            select(Ticket)
            .where(
                Ticket.id == ticket_id,
                Ticket.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        if ticket is None:

            raise TicketNotFoundError(
                "Ticket not found"
            )

        # ------------------------------------
        # 3. 验证工单访问权限
        # ------------------------------------

        if role_code == "ADMIN":

            pass

        elif role_code == "AGENT":

            if ticket.assignee_id != current_user.id:

                raise TicketStatusTransitionForbiddenError(
                    "Agent can only operate assigned tickets"
                )

        elif role_code == "USER":

            if ticket.creator_id != current_user.id:

                raise TicketStatusTransitionForbiddenError(
                    "User can only operate created tickets"
                )

        else:

            raise TicketStatusTransitionForbiddenError(
                "Unsupported role"
            )

        # ------------------------------------
        # 4. 保存修改前的状态
        # ------------------------------------

        old_status = ticket.status
        if expected is not None and (old_status, ticket.assignee_id) != expected:
            raise TicketStatusTransitionNotAllowedError("Ticket changed since confirmation")
        if expected_workflow_revision is not None:
            # 锁内获取最新状态/负责人历史 ID，识别值绕一圈回到原值的情况。
            # 不用 updated_at（数据库秒级精度），也不因普通评论或标题修改误拒绝。
            if current_workflow_revision(db, ticket.id) != expected_workflow_revision:
                raise TicketStatusTransitionNotAllowedError("Ticket workflow changed since confirmation")

        # ------------------------------------
        # 5. 检查状态转换是否合法
        # ------------------------------------

        transition = (
            old_status,
            target_status,
        )

        if transition not in VALID_STATUS_TRANSITIONS:

            raise TicketStatusTransitionNotAllowedError(
                f"Cannot transition from "
                f"{old_status} to {target_status}"
            )

        # ------------------------------------
        # 6. 检查角色是否允许执行该转换
        # ------------------------------------

        if role_code == "ADMIN":

            pass

        elif role_code == "AGENT":

            if transition not in AGENT_STATUS_TRANSITIONS:

                raise TicketStatusTransitionForbiddenError(
                    "Agent cannot perform this status transition"
                )

        elif role_code == "USER":

            if transition not in USER_STATUS_TRANSITIONS:

                raise TicketStatusTransitionForbiddenError(
                    "User cannot perform this status transition"
                )

        # ------------------------------------
        # 7. 修改工单状态
        # ------------------------------------

        # 已解决工单原负责人可能在这期间被停用或降为 USER。
        # 重新打开（以及开始处理）会进入在办状态，须确保负责人仍可用。
        if target_status == "IN_PROGRESS":
            assignee = db.scalar(
                select(User).where(User.id == ticket.assignee_id)
                .with_for_update(read=True).execution_options(populate_existing=True)
            )
            if assignee is None or not assignee.is_active or assignee.role.code != "AGENT":
                raise AssigneeUnavailableError("Original assignee is unavailable")

        ticket.status = target_status

        # ------------------------------------
        # 8. 创建状态变更历史
        # ------------------------------------

        history = TicketHistory(
            ticket_id=ticket.id,
            operator_id=current_user.id,

            action_type="STATUS_CHANGE",
            field_name="status",

            old_value=old_status,
            new_value=target_status,
        )

        db.add(history)

        # ------------------------------------
        # 9. 将状态变更通知写入邮件队列
        # ------------------------------------

        db.flush()
        ticket.workflow_revision = str(history.id)
        recipients = [ticket.creator, ticket.assignee]
        for recipient in recipients:
            if recipient is None or recipient.id == current_user.id:
                continue
            queue_ticket_event_email(
                db,
                recipient=recipient,
                ticket_id=ticket.id,
                ticket_no=ticket.ticket_no,
                event_key=f"ticket:{ticket.id}:status:{history.id}",
                subject="工单状态已更新",
                message=f"工单 {ticket.ticket_no}（{ticket.title}）的状态已从 {old_status} 更新为 {target_status}。",
            )

        # ------------------------------------
        # 10. 审计与工单、历史、邮件队列一起提交，原状态来自锁内读。
        # ------------------------------------
        if not via_ai:
            db.add(AuditLog(
                actor_user_id=current_user.id, actor_username=current_user.username, actor_role=role_code,
                action="ticket.status_changed", resource_type="ticket", resource_id=str(ticket.id),
                description="变更工单状态", details={"from_status": old_status, "to_status": target_status},
                ip_address=ip_address, user_agent=user_agent,
            ))
        db.flush()
        db.refresh(ticket)
        db.commit()
        return ticket

    except Exception:

        db.rollback()

        raise


# ============================================
# 10. 创建工单评论
# ============================================

def create_ticket_comment(
    db: Session,
    ticket_id: int,
    comment_data: TicketCommentCreate,
    current_user: User,
) -> TicketComment:
    """
    创建工单评论。

    1. 获取当前用户角色。
    2. 锁定工单。
    3. 验证用户是否有权访问工单。
    4. 检查工单是否已经关闭。
    5. 创建评论 ORM 对象。
    6. 提交事务。
    """

    try:

        # ------------------------------------
        # 1. 获取用户角色
        # ------------------------------------

        role = current_user.role

        role_code = (
            role.code.strip().upper()
            if role is not None
            and isinstance(role.code, str)
            else None
        )

        # ------------------------------------
        # 2. 构建工单访问条件
        # ------------------------------------

        conditions = [
            Ticket.id == ticket_id,
            Ticket.deleted_at.is_(None),
        ]

        if role_code == "ADMIN":

            pass

        elif role_code == "AGENT":

            conditions.append(
                Ticket.assignee_id == current_user.id
            )

        elif role_code == "USER":

            conditions.append(
                Ticket.creator_id == current_user.id
            )

        else:

            raise UnsupportedTicketRoleError(
                "Unsupported role for commenting"
            )

        # ------------------------------------
        # 3. 锁定工单
        # ------------------------------------

        ticket = db.scalar(
            select(Ticket)
            .where(*conditions)
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        if ticket is None:

            raise TicketNotFoundError(
                "Ticket not found"
            )

        # ------------------------------------
        # 4. 检查工单状态
        # ------------------------------------

        if ticket.status == "CLOSED":

            raise TicketClosedForCommentError(
                "Closed ticket does not accept new comments"
            )

        # ------------------------------------
        # 5. 创建评论
        # ------------------------------------

        new_comment = TicketComment(
            ticket_id=ticket.id,
            user_id=current_user.id,
            content=comment_data.content,
        )

        db.add(new_comment)

        # ------------------------------------
        # 6. 提交事务
        # ------------------------------------

        db.flush()

        # 评论通知对方：Agent/Admin 评论通知创建人；User 评论通知负责人。
        recipients = [ticket.creator, ticket.assignee]
        for recipient in recipients:
            if recipient is None or recipient.id == current_user.id:
                continue
            queue_ticket_event_email(
                db,
                recipient=recipient,
                ticket_id=ticket.id,
                ticket_no=ticket.ticket_no,
                event_key=f"ticket:{ticket.id}:comment:{new_comment.id}",
                subject="工单收到新评论",
                message=f"工单 {ticket.ticket_no}（{ticket.title}）收到来自 {current_user.display_name} 的新评论：\n\n{comment_data.content}",
            )

        db.commit()

        # ------------------------------------
        # 7. 刷新对象
        # ------------------------------------

        db.refresh(new_comment)

        # 重新查询评论，并提前加载作者信息
        created_comment = db.scalar(
            select(TicketComment)
            .options(
                selectinload(TicketComment.user)
            )
            .where(
                TicketComment.id == new_comment.id
            )
        )

        if created_comment is None:
            raise RuntimeError(
                "Created comment could not be reloaded"
            )

        return created_comment

    except Exception:

        db.rollback()

        raise


# ============================================
# 11. 查询工单评论
# ============================================

def list_ticket_comments(
    db: Session,
    current_user: User,
    ticket_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
    archived: bool = False,
) -> tuple[list[TicketComment], int]:
    """
    查询工单评论。

    1. 验证分页参数。
    2. 验证用户是否有权访问工单。
    3. 统计评论总数。
    4. 按创建时间正序查询。
    5. 执行分页。
    6. 返回评论列表和总数。
    """

    # ----------------------------------------
    # 1. 检查分页参数
    # ----------------------------------------

    if page < 1 or not 1 <= page_size <= 100:

        raise ValueError(
            "Invalid pagination parameters"
        )

    # ----------------------------------------
    # 2. 验证工单访问权限
    # ----------------------------------------

    ticket = get_ticket(
        db=db,
        current_user=current_user,
        ticket_id=ticket_id,
        archived=archived,
    )

    # ----------------------------------------
    # 3. 统计评论数量
    # ----------------------------------------

    total = db.scalar(
        select(
            func.count(TicketComment.id)
        ).where(
            TicketComment.ticket_id == ticket.id
        )
    ) or 0

    # ----------------------------------------
    # 4. 分页查询评论
    # ----------------------------------------

    statement = (
        select(TicketComment)

        # 提前加载评论作者
        .options(
            selectinload(TicketComment.user)
        )

        .where(
            TicketComment.ticket_id == ticket.id
        )

        .order_by(
            TicketComment.created_at.asc(),
            TicketComment.id.asc(),
        )

        .offset(
            (page - 1) * page_size
        )

        .limit(page_size)
    )

    comments = db.scalars(
        statement
    ).all()

    # ----------------------------------------
    # 5. 返回结果
    # ----------------------------------------

    return list(comments), int(total)
