import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from decimal import Decimal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# ============================================
# FlowDesk Settings
# ============================================

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    flowdesk_environment: Literal["development", "production"] = "development"

    # MySQL 閰嶇疆

    mysql_host: str = Field(
        default="127.0.0.1",
        min_length=1,
    )

    mysql_port: int = Field(
        default=3306,
        ge=1,
        le=65535,
    )

    mysql_user: str = Field(
        default="root",
        min_length=1,
    )

    mysql_password: SecretStr = Field(
        min_length=1,
    )

    mysql_database: str = Field(
        default="flowdesk_init_test",
        min_length=1,
    )

    mysql_charset: str = "utf8mb4"

    # Relative paths resolve under backend; None keeps the original storage directory.
    attachment_storage_dir: Path | None = None

    @field_validator("attachment_storage_dir", mode="before")
    @classmethod
    def empty_attachment_path(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    # JWT 閰嶇疆

    jwt_secret_key: SecretStr = Field(
        min_length=32,
    )

    jwt_access_token_expire_minutes: int = Field(
        default=30,
        ge=1,
    )

    # SMTP 邮件配置（默认关闭；凭据只保存在 backend/.env）
    smtp_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str | None = None
    smtp_from_name: str = "FlowDesk"
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: int = Field(default=15, ge=3, le=120)
    frontend_base_url: str = "http://127.0.0.1:5173"

    # AI assistant (disabled by default; DeepSeek-compatible API)
    ai_enabled: bool = False
    ai_api_base_url: str = "https://api.deepseek.com"
    ai_api_key: SecretStr | None = None
    ai_model: str = "deepseek-flash"
    ai_timeout_seconds: int = Field(default=45, ge=3, le=90)

    # AI usage cost estimate (DeepSeek Flash peak rates, CNY per 1M tokens).
    # Update these values when the provider changes its public pricing.
    ai_input_price_per_million: Decimal = Field(default=Decimal("2.0"), ge=0)
    ai_cached_input_price_per_million: Decimal = Field(default=Decimal("0.04"), ge=0)
    ai_output_price_per_million: Decimal = Field(default=Decimal("8.0"), ge=0)
    ai_price_currency: str = Field(default="CNY", min_length=3, max_length=3)


    @model_validator(mode="after")
    def validate_production(self):
        if self.flowdesk_environment != "production":
            return self
        if self.mysql_user.strip().lower() in {"root", "mysql.sys", "mysql.session", "mysql.infoschema"}:
            raise ValueError("Production requires a dedicated database account")
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]{0,63}", self.mysql_database):
            raise ValueError("Production database name must be alphanumeric (no grant wildcards)")
        if self.mysql_database.lower() in {"mysql", "sys", "information_schema", "performance_schema"} or self.mysql_database.lower().startswith("flowdeskrestoretest"):
            raise ValueError("Production must not target system or L06 restore databases")
        password = self.mysql_password.get_secret_value()
        if not password.strip() or password.lower().startswith(("replace_", "change_me", "changeme")):
            raise ValueError("Set a real production database password")
        secret = self.jwt_secret_key.get_secret_value()
        if len(secret) < 48 or len(set(secret)) < 12 or secret.lower().startswith(("replace_", "change_me", "changeme")):
            raise ValueError("Generate a new production JWT secret with secrets.token_urlsafe(48)")
        if self.jwt_access_token_expire_minutes > 60:
            raise ValueError("Production JWT lifetime must not exceed 60 minutes")
        validate_public_origin(self.frontend_base_url)
        storage = self.attachment_storage_dir
        if storage is None or not storage.is_absolute() or storage.resolve().is_relative_to(BACKEND_DIR.parent):
            raise ValueError("Production attachment storage must be absolute and outside the project")
        if self.smtp_enabled:
            password = self.smtp_password.get_secret_value() if self.smtp_password else ""
            if not (self.smtp_host and self.smtp_host.strip() and self.smtp_from_email and self.smtp_from_email.strip()
                    and self.smtp_username and self.smtp_username.strip() and password.strip()):
                raise ValueError("Enabled production SMTP requires complete credentials")
            if self.smtp_use_tls == self.smtp_use_ssl:
                raise ValueError("Enabled production SMTP requires exactly one TLS mode")
        if self.ai_enabled:
            key = self.ai_api_key.get_secret_value() if self.ai_api_key else ""
            if not key.strip() or key.lower().startswith(("replace_", "change_me", "changeme")):
                raise ValueError("Enabled production AI requires a real key")
            parts = urlsplit(self.ai_api_base_url)
            if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
                raise ValueError("Enabled production AI requires an HTTPS endpoint without credentials")
        return self


def validate_public_origin(value: str) -> str:
    """Only a canonical origin; HTTP is allowed strictly for loopback rehearsal."""
    try:
        parts = urlsplit(value)
        port = parts.port
        host = parts.hostname
    except ValueError:
        raise ValueError("Invalid frontend origin") from None
    if (not host or any(char.isspace() for char in value) or "*" in value or "\\" in value
            or parts.username is not None or parts.password is not None
            or parts.path not in ("", "/") or parts.query or parts.fragment
            or (port is not None and not 1 <= port <= 65535)):
        raise ValueError("FRONTEND_BASE_URL must be an origin without credentials, path, or wildcard")
    if parts.scheme != "https" and not (parts.scheme == "http" and host in {"127.0.0.1", "localhost"}):
        raise ValueError("Production frontend requires HTTPS except for local loopback rehearsal")
    return host


def load_settings() -> Settings:
    explicit = os.environ.get("FLOWDESK_ENV_FILE")
    if explicit:
        path = Path(explicit)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        if not path.is_file():
            raise RuntimeError("Explicit FlowDesk configuration file does not exist")
        # Dedicated deployment files must not inherit a stale MYSQL_DATABASE or password.
        ambient = set(key.lower() for key in os.environ) & set(Settings.model_fields)
        if ambient:
            raise RuntimeError("Clear conflicting environment variables or use a fresh terminal: "
                               + ", ".join(sorted(key.upper() for key in ambient)))
        return Settings(_env_file=path)
    result = Settings()
    if result.flowdesk_environment == "production":
        raise RuntimeError("Production requires an explicit FLOWDESK_ENV_FILE")
    return result


settings = load_settings()

