from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
    Request,
    status,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import User
from app.schemas.user import (
    AdminUserCreate,
    AdminUserListResponse,
    AdminUserPasswordReset,
    AdminUserStatusUpdate,
    AdminUserUpdate,
    UserEmailUpdate,
    UserRead,
)
from app.services.audit_log_service import record_audit_event
from app.services.user_service import (
    EmailAlreadyExistsError,
    ManagedUserEmailAlreadyExistsError,
    ManagedUserHasActiveTicketsError,
    ManagedUserNotFoundError,
    ManagedUserProtectedError,
    ManagedUserRoleNotFoundError,
    ManagedUserUsernameAlreadyExistsError,
    create_managed_user,
    list_managed_users,
    reset_managed_user_password,
    set_managed_user_active,
    update_managed_user,
    update_user_email,
)


router = APIRouter(prefix="/users", tags=["Users"])


def _raise_managed_user_error(exc: Exception) -> None:
    if isinstance(exc, ManagedUserNotFoundError):
        raise HTTPException(status_code=404, detail="User not found") from exc
    if isinstance(exc, ManagedUserProtectedError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, ManagedUserHasActiveTicketsError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, (ManagedUserEmailAlreadyExistsError, ManagedUserUsernameAlreadyExistsError)):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, ManagedUserRoleNotFoundError):
        raise HTTPException(status_code=503, detail="Requested role is not configured") from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raise exc


@router.get(
    "/agents",
    response_model=list[UserRead],
    summary="查询工单处理人员",
)
def list_agents(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[User]:
    role_code = (
        current_user.role.code.strip().upper()
        if current_user.role is not None and isinstance(current_user.role.code, str)
        else None
    )
    if role_code != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only ADMIN can list agents",
        )

    try:
        from sqlalchemy import select
        statement = (
            select(User)
            .where(User.role.has(code="AGENT"), User.is_active.is_(True))
            .order_by(User.id.asc())
        )
        return list(db.scalars(statement).all())
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed",
        ) from exc


@router.patch(
    "/me/email",
    response_model=UserRead,
    summary="更新当前用户通知邮箱",
)
def update_my_email(
    payload: UserEmailUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    request: Request,
) -> User:
    try:
        old_email = current_user.email
        updated_user = update_user_email(db, current_user, payload.email)
        record_audit_event(
            db, actor=current_user, action="user.notification_email_updated",
            resource_type="user", resource_id=current_user.id,
            description="用户修改通知邮箱",
            details={"changed_fields": ["email"], "email_changed": old_email != updated_user.email},
            request=request,
        )
        return updated_user
    except EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email address already exists",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update notification email",
        ) from exc


# ============================================
# Administrator user management
# ============================================

@router.get(
    "/admin",
    response_model=AdminUserListResponse,
    summary="管理员分页查询用户",
)
def admin_list_users(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    q: Annotated[str | None, Query(max_length=100)] = None,
    role_code: Annotated[Literal["ADMIN", "AGENT", "USER"] | None, Query()] = None,
    is_active: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AdminUserListResponse:
    try:
        items, total = list_managed_users(
            db,
            q=q,
            role_code=role_code,
            is_active=is_active,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        return AdminUserListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not load users",
        ) from exc


@router.post(
    "/admin",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="管理员创建用户",
)
def admin_create_user(
    payload: AdminUserCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> User:
    try:
        created_user = create_managed_user(db, payload)
        record_audit_event(
            db, actor=current_user, action="user.admin_created", resource_type="user",
            resource_id=created_user.id, description="管理员创建用户账号",
            details={"role": payload.role_code}, request=request,
        )
        return created_user
    except (
        ManagedUserEmailAlreadyExistsError,
        ManagedUserUsernameAlreadyExistsError,
        ManagedUserRoleNotFoundError,
    ) as exc:
        _raise_managed_user_error(exc)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Could not create user") from exc


@router.patch(
    "/admin/{user_id}",
    response_model=UserRead,
    summary="管理员修改用户资料",
)
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> User:
    try:
        updated_user = update_managed_user(
            db, user_id, payload, set(payload.model_fields_set),
        )
        record_audit_event(
            db, actor=current_user, action="user.admin_updated", resource_type="user",
            resource_id=user_id, description="管理员修改用户资料或角色",
            details={"changed_fields": sorted(payload.model_fields_set)}, request=request,
        )
        return updated_user
    except (
        ManagedUserNotFoundError,
        ManagedUserProtectedError,
        ManagedUserHasActiveTicketsError,
        ManagedUserEmailAlreadyExistsError,
        ManagedUserRoleNotFoundError,
        ValueError,
    ) as exc:
        _raise_managed_user_error(exc)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Could not update user") from exc


@router.patch(
    "/admin/{user_id}/status",
    response_model=UserRead,
    summary="管理员启用或禁用用户",
)
def admin_update_user_status(
    user_id: int,
    payload: AdminUserStatusUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> User:
    try:
        updated_user = set_managed_user_active(
            db, user_id, payload.is_active, current_user.id,
        )
        record_audit_event(
            db, actor=current_user, action="user.account_enabled" if payload.is_active else "user.account_disabled",
            resource_type="user", resource_id=user_id,
            description="管理员启用用户账号" if payload.is_active else "管理员禁用用户账号",
            details={"is_active": payload.is_active}, request=request,
        )
        return updated_user
    except (
        ManagedUserNotFoundError,
        ManagedUserProtectedError,
        ManagedUserHasActiveTicketsError,
    ) as exc:
        _raise_managed_user_error(exc)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Could not update account status") from exc


@router.post(
    "/admin/{user_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="管理员重置用户密码",
)
def admin_reset_user_password(
    user_id: int,
    payload: AdminUserPasswordReset,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(require_roles("ADMIN"))],
    request: Request,
) -> Response:
    try:
        reset_managed_user_password(
            db, user_id, payload.password.get_secret_value(),
        )
        record_audit_event(
            db, actor=current_user, action="user.password_reset", resource_type="user",
            resource_id=user_id, description="管理员重置用户密码", request=request,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except (ManagedUserNotFoundError, ManagedUserProtectedError) as exc:
        _raise_managed_user_error(exc)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Could not reset password") from exc
