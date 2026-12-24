from datetime import datetime
import re

from pydantic import (
    AliasPath,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
)
from typing import Literal

# ============================================
# 1. 用户注册请求 Schema
# ============================================

class UserCreate(BaseModel):

    # 不允许客户端提交未声明的字段
    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-z0-9_]+$",
    )

    password: SecretStr = Field(
        min_length=1,
    )

    display_name: str = Field(
        min_length=1,
        max_length=100,
    )

    email: str | None = Field(default=None, max_length=254)

    # 用户名：去除空格，统一转换为小写
    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    # 昵称：去除首尾空格
    @field_validator("display_name", mode="before")
    @classmethod
    def strip_display_name(cls, value):
        if isinstance(value, str):
            return value.strip()

        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Email must be a string")
        value = value.strip().lower()
        if not value:
            return None
        if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Invalid email address")
        return value


# ============================================
# 2. 用户响应 Schema
# ============================================

class UserRead(BaseModel):

    # 允许从 SQLAlchemy ORM 对象读取属性
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    email: str | None = None

    role_id: int
    is_active: bool = True

    # 从 ORM 的 user.role.code 中读取角色编码
    role_code: str = Field(
        validation_alias=AliasPath("role", "code"),
    )

    created_at: datetime
    updated_at: datetime



# ============================================
# 3. 当前用户邮箱更新请求
# ============================================

class UserEmailUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(max_length=254)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Email must be a string")
        value = value.strip().lower()
        if not value:
            return None
        if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Invalid email address")
        return value


# ============================================
# 4. 用户登录请求 Schema
# ============================================

class UserLogin(BaseModel):

    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-z0-9_]+$",
    )

    password: SecretStr = Field(
        min_length=1,
    )

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value


# ============================================
# 4. JWT Token 响应 Schema
# ============================================

class Token(BaseModel):

    access_token: str

    token_type: Literal["bearer"] = "bearer"

# ============================================
# 5. 管理员用户管理 Schema
# ============================================

ManagedRoleCode = Literal["AGENT", "USER"]


class AdminUserCreate(BaseModel):
    """管理员创建普通用户或 Agent。"""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-z0-9_]+$")
    password: SecretStr = Field(min_length=10, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=254)
    role_code: ManagedRoleCode

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("display_name", mode="before")
    @classmethod
    def normalize_display_name(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("Display name must not be blank")
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Email must be a string")
        value = value.strip().lower()
        if not value:
            return None
        if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Invalid email address")
        return value


class AdminUserUpdate(BaseModel):
    """管理员可修改的用户资料；用户名不可修改。"""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=254)
    role_code: ManagedRoleCode | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def normalize_display_name(cls, value):
        if value is None:
            return value
        if not isinstance(value, str):
            raise ValueError("Display name must be a string")
        value = value.strip()
        if not value:
            raise ValueError("Display name must not be blank")
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Email must be a string")
        value = value.strip().lower()
        if not value:
            return None
        if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Invalid email address")
        return value


class AdminUserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


class AdminUserPasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=10, max_length=128)


class AdminUserListResponse(BaseModel):
    items: list[UserRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
