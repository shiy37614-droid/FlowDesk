from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Role, Ticket, User
from app.schemas.user import AdminUserCreate, AdminUserUpdate, UserCreate
from app.core.security import hash_password, verify_password

# ============================================
# 1. 自定义业务异常
# ============================================

class UsernameAlreadyExistsError(Exception):
    """用户名已经存在。"""


class DefaultUserRoleNotFoundError(Exception):
    """数据库中不存在默认 USER 角色。"""


class EmailAlreadyExistsError(Exception):
    """Email address is already used by another account."""


# ============================================
# 2. 创建用户
# ============================================

def create_user(
    db: Session,
    user_data: UserCreate,
) -> User:
    """
    创建普通用户。

    1. 检查用户名是否存在。
    2. 查询默认 USER 角色。
    3. 对密码进行 Argon2id 哈希。
    4. 创建用户并提交事务。
    5. 返回创建后的 ORM 对象。
    """

    username = user_data.username

    # ----------------------------------------
    # 检查用户名是否已经存在
    # ----------------------------------------

    existing_user = db.scalar(
        select(User.id).where(
            User.username == username
        )
    )

    if existing_user is not None:
        raise UsernameAlreadyExistsError(
            "Username already exists"
        )

    # ----------------------------------------
    # 查询默认 USER 角色
    # ----------------------------------------

    user_role = db.scalar(
        select(Role).where(
            Role.code == "USER"
        )
    )

    if user_role is None:
        raise DefaultUserRoleNotFoundError(
            "Default USER role is not configured"
        )

    # ----------------------------------------
    # 密码哈希
    # ----------------------------------------

    password_hash = hash_password(
        user_data.password.get_secret_value()
    )

    # ----------------------------------------
    # 创建用户对象
    # ----------------------------------------

    new_user = User(
        username=username,
        password_hash=password_hash,
        display_name=user_data.display_name,
        email=user_data.email,
        role_id=user_role.id,
    )

    db.add(new_user)

    # ----------------------------------------
    # 提交数据库事务
    # ----------------------------------------

    try:
        db.commit()

    except IntegrityError as exc:

        db.rollback()

        # 处理并发注册导致的唯一索引冲突
        existing_user = db.scalar(
            select(User.id).where(
                User.username == username
            )
        )

        if existing_user is not None:
            raise UsernameAlreadyExistsError(
                "Username already exists"
            ) from exc

        # 回滚后重新查询，覆盖两个注册请求同时使用相同邮箱的情况。
        if user_data.email and db.scalar(
            select(User.id).where(User.email == user_data.email)
        ) is not None:
            raise EmailAlreadyExistsError("Email address already exists") from exc

        # 其他数据库完整性错误不能伪装成用户名重复
        raise

    # ----------------------------------------
    # 刷新 ORM 对象
    # ----------------------------------------

    db.refresh(new_user)

    return new_user

# ============================================
# 3. 用户身份验证
# ============================================

def authenticate_user(
    db: Session,
    username: str,
    password: str,
) -> User | None:
    """
    验证用户身份。

    1. 根据用户名查询用户。
    2. 检查用户是否存在。
    3. 验证密码。
    4. 返回用户对象或 None。
    """

    user = db.scalar(
        select(User).where(
            User.username == username
        )
    )

    if user is None:
        return None

    if not verify_password(
        password,
        user.password_hash,
    ):
        return None

    # Disabled accounts cannot obtain new access tokens.
    if not getattr(user, "is_active", True):
        return None

    return user

# ============================================
# 4. 更新当前用户邮箱
# ============================================

def update_user_email(db: Session, user: User, email: str | None) -> User:
    normalized = email.strip().lower() if isinstance(email, str) else None

    if normalized is not None:
        existing = db.scalar(
            select(User.id).where(User.email == normalized, User.id != user.id)
        )
        if existing is not None:
            raise EmailAlreadyExistsError("Email address already exists")

    try:
        user.email = normalized
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(User.id).where(User.email == normalized, User.id != user.id)
        ) if normalized else None
        if existing is not None:
            raise EmailAlreadyExistsError("Email address already exists") from exc
        raise


# ============================================
# 5. 管理员用户管理业务
# ============================================

class ManagedUserNotFoundError(Exception):
    """Managed user does not exist."""


class ManagedUserProtectedError(Exception):
    """Built-in administrator accounts are protected."""


class ManagedUserHasActiveTicketsError(Exception):
    """Agent still owns active tickets."""


class ManagedUserRoleNotFoundError(Exception):
    """Requested role is not configured."""


class ManagedUserEmailAlreadyExistsError(Exception):
    """Email address is already used by another account."""


class ManagedUserUsernameAlreadyExistsError(Exception):
    """Username is already used by another account."""


def list_managed_users(
    db: Session,
    *,
    q: str | None = None,
    role_code: str | None = None,
    is_active: bool | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[User], int]:
    statement = select(User).join(Role, Role.id == User.role_id)
    count_statement = select(func.count(User.id)).join(Role, Role.id == User.role_id)

    if q:
        term = q.strip()
        if term:
            condition = or_(
                User.username.ilike(f"%{term}%"),
                User.display_name.ilike(f"%{term}%"),
                User.email.ilike(f"%{term}%"),
            )
            statement = statement.where(condition)
            count_statement = count_statement.where(condition)

    if role_code:
        statement = statement.where(Role.code == role_code)
        count_statement = count_statement.where(Role.code == role_code)

    if is_active is not None:
        statement = statement.where(User.is_active.is_(is_active))
        count_statement = count_statement.where(User.is_active.is_(is_active))

    total = int(db.scalar(count_statement) or 0)
    items = list(
        db.scalars(
            statement.order_by(User.created_at.desc(), User.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return items, total


def _managed_target(db: Session, user_id: int, *, lock: bool = False) -> User:
    user = (db.scalar(select(User).where(User.id == user_id)
                      .with_for_update().execution_options(populate_existing=True))
            if lock else db.get(User, user_id))
    if user is None:
        raise ManagedUserNotFoundError("User not found")
    if user.role.code == "ADMIN":
        raise ManagedUserProtectedError("Administrator accounts are protected")
    return user


def _has_active_assigned_tickets(db: Session, user_id: int) -> bool:
    # 调用方持有用户写锁。首次分配、转派、批量、自动分派及重新打开
    # 都必须先锁定目标用户；锁定读避免鉴权留下的旧 RR 快照漏掉已提交的工单。
    return db.scalar(
        select(Ticket.id).where(
            Ticket.assignee_id == user_id,
            Ticket.deleted_at.is_(None),
            Ticket.status.in_(("ASSIGNED", "IN_PROGRESS")),
        ).limit(1).with_for_update(read=True)
    ) is not None


def create_managed_user(db: Session, user_data: AdminUserCreate) -> User:
    if db.scalar(select(User.id).where(User.username == user_data.username)) is not None:
        raise ManagedUserUsernameAlreadyExistsError("Username already exists")

    if user_data.email and db.scalar(
        select(User.id).where(User.email == user_data.email)
    ) is not None:
        raise ManagedUserEmailAlreadyExistsError("Email address already exists")

    role = db.scalar(select(Role).where(Role.code == user_data.role_code))
    if role is None:
        raise ManagedUserRoleNotFoundError("Requested role is not configured")

    user = User(
        username=user_data.username,
        password_hash=hash_password(user_data.password.get_secret_value()),
        display_name=user_data.display_name,
        email=user_data.email,
        role_id=role.id,
        role=role,
        is_active=True,
    )
    db.add(user)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if db.scalar(select(User.id).where(User.username == user_data.username)) is not None:
            raise ManagedUserUsernameAlreadyExistsError("Username already exists") from exc
        if user_data.email and db.scalar(
            select(User.id).where(User.email == user_data.email)
        ) is not None:
            raise ManagedUserEmailAlreadyExistsError("Email address already exists") from exc
        raise

    db.refresh(user)
    return user


def update_managed_user(
    db: Session,
    user_id: int,
    payload: AdminUserUpdate,
    fields_set: set[str],
) -> User:
    try:
        user = _managed_target(db, user_id, lock=True)
        if not fields_set.intersection({"display_name", "email", "role_code"}):
            raise ValueError("At least one editable field is required")

        if "display_name" in fields_set:
            if payload.display_name is None:
                raise ValueError("Display name cannot be empty")
            user.display_name = payload.display_name

        if "email" in fields_set:
            if payload.email is not None:
                existing = db.scalar(
                    select(User.id).where(User.email == payload.email, User.id != user.id)
                )
                if existing is not None:
                    raise ManagedUserEmailAlreadyExistsError("Email address already exists")
            user.email = payload.email

        if "role_code" in fields_set:
            if payload.role_code is None:
                raise ValueError("Role cannot be empty")
            current_role_code = user.role.code
            if current_role_code == "AGENT" and payload.role_code == "USER":
                if _has_active_assigned_tickets(db, user.id):
                    raise ManagedUserHasActiveTicketsError(
                        "Agent has active assigned tickets; reassign or resolve them first"
                    )
            role = db.scalar(select(Role).where(Role.code == payload.role_code))
            if role is None:
                raise ManagedUserRoleNotFoundError("Requested role is not configured")
            user.role = role
            user.role_id = role.id

        db.flush()
        db.refresh(user)
        db.commit()
        return user
    except IntegrityError as exc:
        db.rollback()
        if payload.email and db.scalar(
            select(User.id).where(User.email == payload.email, User.id != user_id)
        ) is not None:
            raise ManagedUserEmailAlreadyExistsError("Email address already exists") from exc
        raise
    except Exception:
        db.rollback()
        raise


def set_managed_user_active(
    db: Session,
    user_id: int,
    is_active: bool,
    actor_id: int,
) -> User:
    if user_id == actor_id:
        raise ManagedUserProtectedError("You cannot disable your own account")

    try:
        user = _managed_target(db, user_id, lock=True)
        if not is_active and user.is_active and user.role.code == "AGENT":
            if _has_active_assigned_tickets(db, user.id):
                raise ManagedUserHasActiveTicketsError(
                    "Agent has active assigned tickets; reassign or resolve them first"
                )

        user.is_active = is_active
        db.flush()
        db.refresh(user)
        db.commit()
        return user
    except Exception:
        db.rollback()
        raise


def reset_managed_user_password(
    db: Session,
    user_id: int,
    password: str,
) -> User:
    user = _managed_target(db, user_id)
    user.password_hash = hash_password(password)
    db.commit()
    db.refresh(user)
    return user
