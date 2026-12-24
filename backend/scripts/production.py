"""Explicit production check/serve/one-shot jobs; no database initialization."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
from tempfile import TemporaryFile

# No app imports above main: choose the settings file before Settings is instantiated.
BACKEND_DIR = Path(__file__).resolve().parents[1]
RUNTIME_PRIVILEGES = {"SELECT", "INSERT", "UPDATE", "DELETE"}
logger = logging.getLogger("flowdesk.production")


class DeploymentError(RuntimeError):
    pass


def validate_runtime_grants(grants: list[str], database: str) -> None:
    """Conservative allowlist: direct DML on one alphanumeric DB, no roles or grant options."""
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]{0,63}", database):
        raise DeploymentError("生产库名必须使用字母及数字。")
    collected = set()
    for grant in grants:
        match = re.fullmatch(r"GRANT (.+?) ON (.+?) TO .+", grant, flags=re.IGNORECASE)
        if not match or re.search(r"\bWITH GRANT OPTION\b|\bWITH ADMIN OPTION\b", grant, re.I):
            raise DeploymentError("运行账号包含角色、授权选项或非预期权限。")
        actions, target = match.groups()
        privileges = {part.strip().upper() for part in actions.split(",")}
        if privileges == {"USAGE"} and target == "*.*":
            continue
        if target not in (f"`{database}`.*", f"{database}.*") or not privileges <= RUNTIME_PRIVILEGES:
            raise DeploymentError("运行账号只能具有目标库 SELECT、INSERT、UPDATE、DELETE 权限。")
        collected.update(privileges)
    if collected != RUNTIME_PRIVILEGES:
        raise DeploymentError("运行账号缺少目标库必需的 DML 权限。")


def verify_target(config, expected: str) -> None:
    if config.flowdesk_environment != "production":
        raise DeploymentError("显式配置文件必须设置 FLOWDESK_ENVIRONMENT=production。")
    if config.mysql_database != expected:
        raise DeploymentError("配置库名与 --expect-database 不一致，拒绝运行。")
    if os.environ.get("FLOWDESK_RUN_BACKUP_DRILL") == "1":
        raise DeploymentError("请关闭 L06 演练终端并重新打开生产终端。")


def configure_logging(directory: Path | None, action: str, storage: Path | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if directory is not None:
        if not directory.is_absolute() or not directory.is_dir() or directory.resolve().is_relative_to(BACKEND_DIR.parent):
            raise DeploymentError("日志目录必须预先存在、为绝对路径且在项目之外。")
        if storage is not None:
            target, attachment = directory.resolve(), storage.resolve()
            if target.is_relative_to(attachment) or attachment.is_relative_to(target):
                raise DeploymentError("日志目录必须与附件目录相互独立。")
        handlers.append(RotatingFileHandler(directory / f"{action}.log", maxBytes=5 * 1024 * 1024,
                                            backupCount=5, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=handlers)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


def preflight(config, engine, expected: str, dist: Path, storage: Path, *, port: int | None = None) -> None:
    from sqlalchemy import text
    from app.core.deployment import dist_available
    from scripts.check_schema import check_schema
    from urllib.parse import urlsplit

    verify_target(config, expected)
    origin = urlsplit(config.frontend_base_url)
    if port is not None and origin.scheme == "http" and (origin.port or 80) != port:
        raise DeploymentError("本机 HTTP 演练的 FRONTEND_BASE_URL 端口必须匹配 --port。")
    if not dist_available(dist):
        raise DeploymentError("缺少前端构建产物，请先执行 npm ci 和 npm run build。")
    if not storage.is_dir() or storage.resolve().is_relative_to(BACKEND_DIR.parent):
        raise DeploymentError("请提前创建项目之外的独立附件目录并配置访问权限。")
    try:
        with TemporaryFile(dir=storage) as probe:
            probe.write(b"FlowDesk readiness probe")
            probe.flush()
    except OSError:
        raise DeploymentError("附件目录不可写。") from None

    with engine.connect() as connection:
        actual, tz = connection.execute(text("SELECT DATABASE(), @@session.time_zone")).one()
        if actual != expected or tz != "+00:00":
            raise DeploymentError("实际连接库或 UTC 会话时区不符合预期。")
        grants = list(connection.execute(text("SHOW GRANTS FOR CURRENT_USER")).scalars())
        validate_runtime_grants(grants, expected)
        if check_schema(connection):
            raise DeploymentError("业务表结构未通过检查；请由独立维护账号按 README 核对，勿重跑初始化。")
    logger.info("[通过] 生产预检：目标库、UTC、最小权限、18 张业务表、前端构建及附件可写。")


@contextmanager
def job_lock(engine, database: str, job: str):
    """One cooperative scheduler process per DB and job, holding a dedicated DB connection."""
    from sqlalchemy import text

    # MySQL named locks are server-scoped; hash the database name to stay below 64 chars.
    name = "flowdesk:" + hashlib.sha256(f"{database}:{job}".encode()).hexdigest()[:48]
    with engine.connect() as connection:
        result = connection.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": name}).scalar_one()
        if result != 1:
            raise DeploymentError("同库任务正在运行或锁不可用，本次拒绝执行。")
        try:
            yield
        finally:
            # Invalidate on any release failure, so a connection cannot retain a lock in pool.
            try:
                released = connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": name}).scalar_one()
                if released != 1:
                    connection.invalidate()
            except Exception:
                connection.invalidate()
                raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "serve", "email", "sla"))
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--expect-database", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--log-dir", type=Path, help="Existing absolute private log directory")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be 1..65535")
    try:
        path = args.env_file.resolve()
        if not path.is_file():
            raise DeploymentError("显式生产配置文件不存在。")
        os.environ["FLOWDESK_ENV_FILE"] = str(path)
        from app.core.config import settings
        from app.core.deployment import FRONTEND_DIST
        from app.db.session import engine
        from app.services.file_storage_service import STORAGE_DIR

        verify_target(settings, args.expect_database)
        configure_logging(args.log_dir, args.action, STORAGE_DIR)
        preflight(settings, engine, args.expect_database, FRONTEND_DIST, STORAGE_DIR,
                  port=args.port if args.action == "serve" else None)
        if args.action == "check":
            return 0
        if args.action == "serve":
            import uvicorn
            # HTTPS is terminated by a same-machine reverse proxy, never bind all NICs.
            uvicorn.run("app.main:app", host="127.0.0.1", port=args.port,
                        proxy_headers=True, forwarded_allow_ips="127.0.0.1",
                        server_header=False, access_log=False, log_config=None)
        else:
            with job_lock(engine, settings.mysql_database, args.action):
                if args.action == "email":
                    from app.jobs.email_worker import main as run_email
                    result = run_email()
                else:
                    from app.jobs.sla_monitor import main as run_sla
                    result = run_sla()
                logger.info("%s job summary: %s", args.action, result)
        return 0
    except DeploymentError as exc:
        logger.error("[拒绝] %s", exc)
    except Exception as exc:
        # Never echo input settings, connection strings, raw SQL or provider responses.
        logger.error("[失败] %s。请核对配置文件、数据库、权限和运行端口；未打印敏感值。",
                     type(exc).__name__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
